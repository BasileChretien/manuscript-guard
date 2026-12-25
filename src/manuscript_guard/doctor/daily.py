"""The daily update: once a day, the first manuscript-guard command starts `doctor`'s updates in
a process of its own and does not wait for it (`start`).

That process (`run`) updates what is out of date and installs what the project lacks, with no
yes; outside a project it installs nothing. Basile chose this on 2026-12-12, in place of the
typed yes of 2026-12-11. It never starts on a CI runner (`on_a_runner`), under `--offline`,
from `doctor`, `init`, a hook or pre-commit, from `serve` or a command it runs, where no
request may leave the machine (`MANUSCRIPT_GUARD_NO_NETWORK`, as in the test suite), or where
`MANUSCRIPT_GUARD_NO_UPDATES` is set. It takes nothing that asks for an administrator's
rights: apt's sudo is not run, and winget is held to installers for the user alone. Nor does
it run pip in a conda environment (Basile, 2026-12-17): a copy conda or pixi installed is
updated by conda or pixi, and pip's own copy there waits for the yes. So does a pypdf with a
known flaw (`old_pypdf`), whatever installed it, but where the update of manuscript-guard itself,
by uv or pixi global, renews the whole environment both are in. In a pixi workspace no update
here touches that pypdf: it stays at the lock, and `doctor` says to run `pixi update pypdf`.
Each program it could not update or install is named for `doctor --install`, which asks the
person's yes. What it did is kept in `report.json`, and the next `doctor`, `next` or
`check --next` says it once (`notice`).

Nothing in it may stop the command that started it: every failure to start is silent, and
the run itself writes to its own log.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import replace
from datetime import date
from pathlib import Path, PureWindowsPath

from manuscript_guard.digest_cache import in_ci
from manuscript_guard.streams import in_a_job

OFF = "MANUSCRIPT_GUARD_NO_UPDATES"
#: Where its files go, in place of the user's own state folder.
FOLDER = "MANUSCRIPT_GUARD_UPDATES"
NO_NETWORK = "MANUSCRIPT_GUARD_NO_NETWORK"
LAST, REPORT, LOG, LOCK = "last.json", "report.json", "log.txt", "running"
#: Seconds after which a run that left its lock behind is taken to have ended.
LOCK_AGE = 6 * 3600
#: The commands that never start it: `doctor` is the person's own way to the same updates,
#: a hook runs in every agent's session under a time limit, and `init` makes the project the
#: run reads, which a run started beside it could find with no `paper.yaml` yet, or half
#: written (round 1 of the review of #1070): the next command starts it. `serve` is started by
#: the desktop app, which asks before it installs anything and is updated as a whole (Basile,
#: 2026-12-17); nor does a command `serve` runs start it (`streams.in_a_job`).
NOT_FROM = frozenset({"doctor", "hook", "init", "serve"})
#: What a CI runner that sets no `CI` sets in its place: Azure Pipelines, Jenkins, AWS
#: CodeBuild, TeamCity and Bamboo (round 1 of the review of #1070).
RUNNERS = ("TF_BUILD", "JENKINS_URL", "CODEBUILD_BUILD_ID", "TEAMCITY_VERSION", "bamboo_planKey")
#: What pre-commit sets in every hook it runs. It runs `check` from .pre-commit-hooks.yaml in
#: an environment of its own, holding the release the paper's configuration names (`rev:`),
#: where the update would install the latest over it; and it runs on every commit, as `hook`
#: runs in every agent's session.
PRE_COMMIT = "PRE_COMMIT"
_TRUE = ("1", "true", "yes", "on")

# Windows: no console window, a process group of its own, and out of the job that may end
# the command's children with it, where the job allows that.
_CREATE_NEW_PROCESS_GROUP = 0x00000200
_CREATE_NO_WINDOW = 0x08000000
_CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def _set(environ: Mapping[str, str], name: str) -> bool:
    return environ.get(name, "").strip().lower() in _TRUE


def on_a_runner(environ: Mapping[str, str]) -> bool:
    """Whether this is a CI runner: `CI` set to anything but "", 0, false, no or off, as
    `digest_cache.in_ci` reads it, or one of `RUNNERS` set to anything."""
    return in_ci(environ) or any(environ.get(name, "").strip() for name in RUNNERS)


def folder(environ: Mapping[str, str] | None = None) -> Path | None:
    """Where its files are kept; None where it is off, on a CI runner, or offline by setting."""
    environ = os.environ if environ is None else environ
    if _set(environ, OFF) or on_a_runner(environ) or environ.get(NO_NETWORK):
        return None
    if environ.get(FOLDER):
        return Path(environ[FOLDER])
    if os.name == "nt":
        base = environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "manuscript-guard" / "updates"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "manuscript-guard" / "updates"
    state = environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(state) / "manuscript-guard" / "updates"


def _read(path: Path) -> dict:
    try:
        read = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return read if isinstance(read, dict) else {}


def _write(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def due(command: str | None, args: object, here: Path | None, today: date) -> bool:
    """Whether `command` starts today's run: not from one of `NOT_FROM`, not as a job of
    `serve`'s, not offline, and not where it ran today already."""
    if here is None or not command or command in NOT_FROM or getattr(args, "offline", False):
        return False
    if in_a_job():
        return False
    return _read(here / LAST).get("date") != today.isoformat()


def _locked(here: Path, now: float) -> bool:
    """Take the lock; False where another run holds it."""
    lock = here / LOCK
    try:
        if lock.exists() and now - lock.stat().st_mtime > LOCK_AGE:
            lock.unlink()
        descriptor = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except OSError:
        return False
    os.close(descriptor)
    return True


def start(command: str | None, args: object, root: Path, *,
          environ: Mapping[str, str] | None = None, today: date | None = None,
          popen: Callable = subprocess.Popen, now: Callable[[], float] = time.time) -> bool:
    """Start today's run for the project at `root`, where it is due; True where one was
    started. It never raises: a run that cannot start waits for the next command."""
    try:
        environ = os.environ if environ is None else environ
        here = None if environ.get(PRE_COMMIT) else folder(environ)
        today = today or date.today()
        if not due(command, args, here, today):
            return False
        here.mkdir(parents=True, exist_ok=True)
        if not _locked(here, now()):
            return False
    except Exception:  # noqa: BLE001 - nothing here may stop the command that started it
        return False
    try:
        _write(here / LAST, {"date": today.isoformat()})
        argv = [sys.executable, "-m", "manuscript_guard.doctor.daily", str(root)]
        with open(here / LOG, "a", encoding="utf-8") as log:
            log.write(f"--- {today.isoformat()}, started by `{command}` for {root}\n")
            log.flush()
            _spawn(popen, argv, log)
        return True
    except Exception:  # noqa: BLE001
        # No run holds the lock it took, so that the next day's command can start one.
        with contextlib.suppress(OSError):
            (here / LOCK).unlink()
        return False


def _spawn(popen: Callable, argv: list[str], log) -> None:
    common = {"stdin": subprocess.DEVNULL, "stdout": log, "stderr": subprocess.STDOUT,
              "close_fds": True}  # fmt: skip
    if os.name != "nt":
        popen(argv, start_new_session=True, **common)
        return
    flags = _CREATE_NEW_PROCESS_GROUP | _CREATE_NO_WINDOW
    try:
        popen(argv, creationflags=flags | _CREATE_BREAKAWAY_FROM_JOB, **common)
    except OSError:
        # A job that does not allow it refuses the breakaway: start inside it.
        popen(argv, creationflags=flags, **common)


# ---------------------------------------------------------------------------- the run


def unattended(argv: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    """The commands `argv` becomes with no one to answer; none for what asks for an
    administrator's rights, sudo.

    winget is held to installers for the user alone (`--scope user`), so that no window asks
    for an administrator's rights, and asks nothing. It is given one program at a time: where
    one of several ids finds no copy for the user (a program installed for every user), winget
    stops the whole command ("Not all queries returned one result", 0x8A150067) and the others
    are not updated either, as winget 1.30's log showed on 2026-12-12.

    conda asks before it changes an environment, and is answered `--yes`."""
    if argv and argv[0] == "sudo":
        return ()
    if len(argv) > 1 and argv[1] == "update" and PureWindowsPath(argv[0]).stem.lower() == "conda":
        return ((*argv, "--yes"),)
    if argv[:2] not in (("winget", "install"), ("winget", "upgrade")):
        return (argv,)
    options: list[str] = []
    ids: list[str] = []
    words = iter(argv[2:])
    for word in words:
        if word == "--source":
            options += [word, next(words, "winget")]
        elif word.startswith("-"):
            options.append(word)
        else:
            ids.append(word)
    head = (*argv[:2], "--scope", "user", "--silent", "--disable-interactivity", *options)
    return tuple((*head, package) for package in ids)


def run(root: Path, *, machine=None, here: Path | None = None, runner: Callable = subprocess.run,
        transport=None, out: Callable = print, today: date | None = None) -> dict:
    """Update and install, with no yes, what `doctor --install` would, but what asks for an
    administrator's rights; then ask again what is there and out of date, and keep the report."""
    from manuscript_guard import doctor
    from manuscript_guard.doctor import install as installing
    from manuscript_guard.doctor import versions
    from manuscript_guard.doctor.probe import FOUND, _r

    if machine is None:
        machine = doctor.here()
        fresh = lambda: _fresh(machine)  # noqa: E731 - PATH as an install has just left it
    else:
        fresh = lambda: machine  # noqa: E731
    project = doctor.read_project(root)

    def look(machine):
        seen = doctor.in_project(doctor.look(machine), project)
        return seen, versions.check(machine, seen, renv=project.renv)

    seen, latest = look(machine)
    # Outside a project it installs nothing and only updates: Basile's yes of 2026-12-12 was
    # for what the project needs, and doctor marks no piece needed by a project there is not
    # (round 1 of the review of #1070).
    planned = doctor.plan(seen, project, machine.system, machine.which, latest,
                          install=project.root is not None)
    ran, skipped = [], []
    held = {tuple(argv) for version in latest.values() if version.attended
            for argv in version.commands}  # fmt: skip
    # pixi global updates an environment whole: a command manuscript-guard's own update needs
    # is not held for the pypdf beside it.
    held -= {tuple(argv) for version in latest.values() if not version.attended
             for argv in version.commands}  # fmt: skip
    for argv in (*planned.commands, *planned.updates):
        if tuple(argv) in held:
            skipped.append(tuple(argv))
            out(f"not run without your yes: {' '.join(argv)}")
            continue
        commands = unattended(tuple(argv))
        if not commands:
            skipped.append(tuple(argv))
        for command in commands:
            ran.append(" ".join(command))
            out(f"run: {' '.join(command)}")
            _quiet(command, runner, installing.INSTALL_LIMIT, out)
    # An renv project's library is left at its lock: renv::restore() is the author's.
    if planned.r_code and not project.renv:
        rscript = _r(fresh(), quick=True)[0].path
        if rscript:
            ran.append("R: " + planned.r_code)
            _quiet((rscript, "--vanilla", "-e", planned.r_code), runner,
                   installing.R_INSTALL_LIMIT, out)  # fmt: skip
    saved = None
    if planned.better_bibtex:
        try:
            saved = str(installing.fetch_better_bibtex(
                installing.downloads_folder(machine.home), transport).path)
        except (installing.NotFetched, OSError) as exc:
            out(f"Better BibTeX was not fetched: {exc}")
    after, newest = look(fresh())
    # What waited for the yes and is up to date all the same: uv upgrades every package of
    # manuscript-guard's environment with it, a pypdf there too (round 1 of the review of #1229).
    done = {tuple(argv) for key, version in latest.items() if version.attended
            and key in newest and newest[key].state == versions.CURRENT
            for argv in version.commands}  # fmt: skip
    report = {
        "date": (today or date.today()).isoformat(),
        "installed": [key for key in planned.installs if after[key].state == FOUND],
        "updated": [key for key in planned.updated
                    if key in newest and newest[key].state == versions.CURRENT],
        "left": [key for key in planned.installs if after[key].state != FOUND]
        + [key for key in planned.updated
           if key not in newest or newest[key].state != versions.CURRENT],
        "skipped": [" ".join(argv) for argv in skipped if argv not in done],
        "better_bibtex": saved,
        "ran": ran,
        "seen": False,
    }
    if here is not None:
        _write(here / REPORT, report)
    return report


def path_now() -> str | None:
    """On Windows, PATH as a process started now would have it, the system's and then the
    user's, which an installer may have just changed; None elsewhere, where PATH is the
    shell's to set and an install puts its program on the one there is."""
    if os.name != "nt":
        return None
    import winreg

    parts = []
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE,
                       r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):  # fmt: skip
        try:
            with winreg.OpenKey(hive, key) as opened:
                value, _kind = winreg.QueryValueEx(opened, "Path")
        except OSError:
            continue
        parts.append(os.path.expandvars(str(value)))
    return os.pathsep.join(parts) or None


def _fresh(machine):
    """`machine` with `which` reading PATH as it is now (`path_now`)."""
    path = path_now()
    if path is None:
        return machine
    return replace(machine, which=lambda name: shutil.which(name, path=path))


def _quiet(argv, runner: Callable, limit: int, out: Callable) -> bool:
    """`argv` run with nothing to type into, its output to the log."""
    try:
        done = runner(list(argv), timeout=limit, check=False, stdin=subprocess.DEVNULL,
                      capture_output=True, text=True, encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as exc:
        out(f"  {argv[0]} could not be run or did not finish: {exc}")
        return False
    out(f"  exited {done.returncode}\n{done.stdout or ''}{done.stderr or ''}".rstrip())
    return done.returncode == 0


# ---------------------------------------------------------------------------- what it did


def notice(environ: Mapping[str, str] | None = None) -> str | None:
    """The last run's report in a sentence, once: None where there is none not yet said."""
    from manuscript_guard.doctor.versions import label

    here = folder(environ)
    if here is None:
        return None
    report = _read(here / REPORT)
    if not report or report.get("seen"):
        return None

    def names(key: str) -> str:
        keys = [k for k in report.get(key) or [] if isinstance(k, str)]
        labels = [_label(label, k) for k in keys]
        return labels[0] if len(labels) == 1 else (
            f"{', '.join(labels[:-1])} and {labels[-1]}" if labels else "")

    parts = []
    if names("updated"):
        parts.append(f"updated {names('updated')}")
    if names("installed"):
        parts.append(f"installed {names('installed')}")
    said = f"The daily update of {report.get('date', 'today')} " + (
        "; ".join(parts) if parts else "changed nothing")
    if report.get("better_bibtex"):
        said += (f"; it saved Better BibTeX's file as {report['better_bibtex']}, for Zotero's "
                 "Tools > Plugins window")
    if names("left") or report.get("skipped"):
        left = names("left") or "what asks for an administrator's rights"
        said += (f". Left for `manuscript-guard doctor --install`, which asks your yes: {left}"
                 " (an administrator's rights, an update that waits for your yes, or a failed "
                 "install, as its log says)")
    said += (". A program that was open meanwhile, a Claude session among them, keeps the old "
             f"version until it is restarted. To turn the daily update off, set {OFF}=1.")
    with contextlib.suppress(OSError):
        _write(here / REPORT, {**report, "seen": True})
    return said


def _label(label: Callable[[str], str], key: str) -> str:
    try:
        return label(key)
    except KeyError:
        return key


def main(argv: list[str]) -> int:
    # The log is UTF-8, and what a package manager prints may be in any language: printed in
    # the console's code page, winget's Japanese ended the run (2026-12-12).
    with contextlib.suppress(AttributeError, ValueError):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    root = Path(argv[0]) if argv else Path.cwd()
    here = folder()
    try:
        run(root, here=here)
    except Exception as exc:  # noqa: BLE001 - the log is the only place it can say so
        print(f"the daily update stopped: {type(exc).__name__}: {exc}")
        return 1
    finally:
        if here is not None:
            with contextlib.suppress(OSError):
                (here / LOCK).unlink()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
