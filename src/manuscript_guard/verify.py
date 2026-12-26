"""Re-running the analysis and comparing what comes out.

Every other check on `results/` asks whether the file has been *disturbed*. That is a
question about a digest, and a digest can be recomputed: edit a fragment, run `sha256sum`
into the sidecar, and G1 sees nothing. The same is true one level up — change the input data
and rewrite the declared input hash in the same file it protects. The integrity checks
detect accident and drift, which is what they were built for, and an author willing to spend
thirty seconds walks past them.

This asks a different question: **does the analysis still produce these numbers?** A digest
can be forged. A result cannot be forged into existence — either the code emits it or it
does not. So the analysis is re-run into a scratch directory and the fragments are compared
value by value.

Deliberately a separate command rather than part of `check`. It executes the project's own
code, which `check` must never do — a gate that runs arbitrary code cannot be run on a
manuscript someone sent you. And it is slow, in proportion to the analysis rather than to
the manuscript.

What it cannot do is make a non-deterministic analysis agree with itself. A simulation
without a seed, a bootstrap, a model with a random start: those differ every run and the
report says so rather than calling them tampering. Setting a seed is the fix, and it is a
thing worth being told about anyway.

**And it cannot hide from the code it runs.** An adversarial review made this concrete: the
scratch run once announced itself twice over, through a `MANUSCRIPT_GUARD_VERIFY` variable
in the environment and through the literal string `manuscript-guard-verify-` in the temp
directory name. Either was enough for two lines in an analysis to copy a stashed fragment
into place under verification and compute honestly the rest of the time — 17/17 reproduced,
exit 0, over a manuscript whose headline estimate was invented. Both signals are gone, and
neither should come back.

That removes the easy tells, not the possibility. A script can still read `__file__`, notice
it is somewhere under the system temp directory, and behave differently; short of running
the analysis in a sandbox that lies about the filesystem, it always could. So the honest
statement of what this command proves is:

> Re-running the analysis produced these numbers. If the analysis is written to detect that
> it is being re-run, this proves nothing.

That is still far stronger than a digest, which can be recomputed by anyone who can edit the
file, and it is the difference between an author who edited a results file and an author who
wrote code to deceive their own toolkit. It does not reach the second.
"""

from __future__ import annotations

import contextlib
import json
import math
import os
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from functools import partial
from pathlib import Path

from manuscript_guard import process_tree
from manuscript_guard.findings import FAIL, WARN, Finding, Report, cut
from manuscript_guard.other_computers import other_computer
from manuscript_guard.said import say

GATE = "VERIFY"

# How to run an analysis, by suffix. R is invoked through Rscript rather than R CMD BATCH so
# that a non-zero exit is a non-zero exit.
RUNNERS: dict[str, list[str]] = {
    ".py": [sys.executable],
    ".r": ["Rscript", "--vanilla"],
    ".rmd": ["Rscript", "--vanilla", "-e", "rmarkdown::render(commandArgs(TRUE)[1])"],
    ".qmd": ["quarto", "render"],
}

#: The suffixes Rscript runs: what `--rscript` and `RSCRIPT_VARIABLE` choose the R for.
R_SUFFIXES = frozenset({".r", ".rmd"})
#: The variable naming the Rscript this machine runs an R script with, where the first on
#: PATH is not the R the analysis needs (a real paper's cohort script needed R 4.6.1 and PATH
#: gave 4.3.3). A machine's, so not in paper.yaml. The analysis inherits it as it inherits the
#: rest of the environment: set for good, it is there in an ordinary run as in this one, and
#: `--rscript` names an R for one run without the analysis seeing it.
RSCRIPT_VARIABLE = "MANUSCRIPT_GUARD_RSCRIPT"

#: The suffix of the scripts `--python` and `PYTHON_VARIABLE` choose the Python for.
PYTHON_SUFFIXES = frozenset({".py"})
#: The variable naming the Python this machine runs a Python script with. Where neither it nor
#: `--python` names one, the project's own `.venv` runs it, and manuscript-guard's own Python
#: where there is none (Basile, 2026-12-24): manuscript-guard installed by pipx, or inside the
#: desktop app, has none of the packages an analysis uses.
PYTHON_VARIABLE = "MANUSCRIPT_GUARD_PYTHON"
#: The virtual environment a project keeps beside its paper, as `python -m venv .venv`, uv and
#: the editors name it, and where its Python is on this system.
ENVIRONMENT = ".venv"
_ITS_PYTHON = "Scripts/python.exe" if sys.platform == "win32" else "bin/python"

#: Seconds one script may run, where `--timeout`, `TIMEOUT_VARIABLE` and paper.yaml's
#: `verify: {timeout: N}` say nothing, in that order.
TIMEOUT = 1800
TIMEOUT_VARIABLE = "MANUSCRIPT_GUARD_VERIFY_TIMEOUT"
#: The warnings that say a re-run was made in another environment than the results were
#: written in: `record_verified` keeps them, for `check` to say.
ENVIRONMENT_CODES = ("rerun-other-interpreter", "rerun-r-not-locked")
#: The longest limit taken: seven days. Windows waits on a 32-bit count of milliseconds, about
#: 49.7 days, and a limit past it, typed to mean "no limit", wrapped round
#: or raised with the script still running (round 1 of #820).
MOST_SECONDS = 7 * 24 * 3600


class VerifyError(Exception):
    """The verification could not be run at all."""


@dataclass
class Comparison:
    """What one fragment's re-run produced, against what is on disk."""

    fragment: str
    ran: bool = True
    agreed: tuple[str, ...] = ()
    differed: tuple[tuple[str, object, object], ...] = ()
    only_on_disk: tuple[str, ...] = ()
    only_on_rerun: tuple[str, ...] = ()
    error: str | None = None
    # Software versions (`em.software`) the re-run found other than the ones on disk. The
    # environment, not a result: the re-run is reported, and not as a failure to reproduce.
    environment: tuple[tuple[str, object, object], ...] = ()
    # The parameters the analysis declares whose names say they seed a random draw.
    seeds: tuple[str, ...] = ()
    # What ran the script: its language, its version (None where it did not say) and the
    # program as its runner holds it: an R or a Python named by its option or its variable,
    # made absolute; the Python of the project's `.venv`; otherwise the name PATH finds, or
    # this Python. None where nothing ran it.
    interpreter: tuple[str, str | None, str] | None = None
    # The language and version the fragment on disk was written with, and the re-run's,
    # where the two differ (`provenance.session`): the environment, as `environment` is.
    session: tuple[str, str, str] | None = None

    @property
    def ok(self) -> bool:
        return self.ran and not (self.differed or self.only_on_disk or self.only_on_rerun)


@dataclass
class VerifyReport:
    comparisons: list[Comparison] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)
    # The R version renv.lock pins (`R$Version`), where the project has one.
    r_pinned: str | None = None

    @property
    def ok(self) -> bool:
        return bool(self.comparisons) and all(c.ok for c in self.comparisons)

    @property
    def verified_nothing(self) -> bool:
        """No fragment was actually re-run.

        `all([])` is True, so a run in which every fragment was skipped — an R project on a
        machine without Rscript, or `--only` naming a fragment that no longer exists —
        reported success and exited 0. The printed report said so in words; the exit code,
        which is what CI reads, did not. That is the same "not checked looks like checked"
        failure this command exists to close one level down.
        """
        return not self.comparisons


def runner_for(script: Path, rscript: str | None = None, *, python: str | None = None,
               root: Path | None = None) -> list[str] | None:  # fmt: skip
    """The command that runs this script, or None when nothing here knows how. An R script
    runs with `rscript` where it is given, else with the Rscript `RSCRIPT_VARIABLE` names,
    else with the first on PATH; one named is made absolute, since the script runs in a
    copy of the project and not where it was named (round 1 of #820).

    A Python script runs with `python`, else with the Python `PYTHON_VARIABLE` names, else with
    the one of the `.venv` of the project at `root`, else with this one. `root` is given for
    the person's own project alone: a package is somebody else's, and `vault run` shows the
    person every script changed before it reads the data, and nothing of a hidden folder."""
    template = RUNNERS.get(script.suffix.lower())
    if template is None:
        return None
    named = _named(script, rscript, python)
    if named is not None:
        found = shutil.which(named[0])
        if found is None:
            return None
        template = [os.path.abspath(found), *template[1:]]
    elif root is not None and script.suffix.lower() in PYTHON_SUFFIXES:
        template = [project_python(root) or template[0], *template[1:]]
    if shutil.which(template[0]) is None and template[0] != sys.executable:
        return None
    return template


def project_python(root: Path) -> str | None:
    """The Python of the project's own `.venv`, where it holds one for this system: not the
    folder of another system's. On Windows one whose base Python is gone is still taken, its
    launcher being there, and each script then fails. Its path is not resolved, since a link
    followed to the Python it was made from is no longer the environment's."""
    environment = Path(os.path.abspath(root)) / ENVIRONMENT
    python = environment / _ITS_PYTHON
    return str(python) if (environment / "pyvenv.cfg").is_file() and python.is_file() else None


def _named(script: Path, rscript: str | None, python: str | None) -> tuple[str, str] | None:
    """The R or the Python named to run `script`, and what named it: `--rscript` or
    `--python`, else the variable; None where neither names one."""
    suffix = script.suffix.lower()
    if suffix in R_SUFFIXES:
        by_flag, flag, variable = rscript, "--rscript", RSCRIPT_VARIABLE
    elif suffix in PYTHON_SUFFIXES:
        by_flag, flag, variable = python, "--python", PYTHON_VARIABLE
    else:
        return None
    for given, by in ((by_flag, flag), (os.environ.get(variable), variable)):
        if given:
            return given, by
    return None


def _within(program: str, folder: Path) -> bool:
    """Whether opening `program` passes through `folder`: the path is followed a step at a time,
    each link on the way read, as the system opens it, since who writes in the folder can change
    whatever lies in it, a link out of it too. The folder is known by its identity, not its
    name, which a system may take in either case."""
    # Windows takes `..` by the words before it opens anything; elsewhere it is a step.
    path = Path(os.path.normpath(program) if os.name == "nt" else program)
    at, steps = Path(path.anchor), list(path.parts[1:])
    for _ in range(4096):  # links that go round in a circle open nothing
        if not steps:
            return False
        step = steps.pop(0)
        if step == os.pardir:
            at = at.parent
            continue
        with contextlib.suppress(OSError):
            if os.path.samefile(at, folder):
                return True
        try:
            leads = Path(os.readlink(at / step))
        except (OSError, ValueError):
            at = at / step
            continue
        if leads.is_absolute():
            at = Path(leads.anchor)
        steps = [one for one in leads.parts if one != leads.anchor] + steps
    return True


def named_problem(script: Path, rscript: str | None = None, *, python: str | None = None,
                  apart: tuple[Path, str] | None = None) -> str | None:  # fmt: skip
    """What is wrong with the R or the Python named to run `script`: that it is no program
    here. None where none is named for a script of its kind, or where the one named is there.
    An R is read only where an R script is to run, and a Python where a Python one is, so that a
    project is not refused for a variable it never needed (round 1 of #820); `verify`, its
    receipt and `vault run` say the same words.

    `apart` is a folder whose Python is not to run, and what it is called: the package of
    somebody else, or for `vault run` the project, where an agent writes. A Python named must
    then be a whole path, since any other is looked for from the current folder, often that one."""
    named = _named(script, rscript, python)
    if named is None:
        return None
    given, by = named
    if apart is not None and script.suffix.lower() in PYTHON_SUFFIXES:
        folder, called = apart
        if not os.path.isabs(given):
            return (f"{by} names {given!r}, which is not a whole path: give the one of a Python "
                    f"outside {called}")  # fmt: skip
        # The path `runner_for` starts it by, `..` taken by the words.
        if _within(os.path.abspath(shutil.which(given) or given), folder):
            return (f"{by} names {given!r}, which is inside {called}: what is there is not "
                    "yours alone to change. Name a Python outside it")  # fmt: skip
    if shutil.which(given) is None:
        return f"{by} names {given}, which is not a program on this machine"
    return None


def seconds(given: object, by: str) -> int:
    """`given` read as a limit in seconds, by what gave it: a whole number from 1 to
    `MOST_SECONDS`, written as text or as a number with nothing after its point. Refused,
    naming `by`, otherwise."""
    number: int | None = None
    if isinstance(given, bool):
        number = None
    elif isinstance(given, int):
        number = given
    elif isinstance(given, float) and given.is_integer():
        number = int(given)
    elif isinstance(given, str):
        try:
            number = int(given.strip())
        except ValueError:
            number = None
    if number is None or number < 1:
        raise VerifyError(f"{by} is {given!r}: give it a whole number of seconds, 1 or more")
    if number > MOST_SECONDS:
        raise VerifyError(f"{by} is {given!r}: the longest limit taken is {MOST_SECONDS} s, "
                          "7 days")  # fmt: skip
    return number


def time_limit(project, given: int | None = None) -> tuple[int, str]:
    """The seconds one script may run, and what set them: `given` (`--timeout`), else
    `TIMEOUT_VARIABLE`, else paper.yaml's `verify: {timeout: N}`, else `TIMEOUT`. A
    variable that is no whole number of seconds is refused, as the schema refuses one in
    paper.yaml."""
    if given is not None:
        return seconds(given, "--timeout"), "--timeout"
    said = os.environ.get(TIMEOUT_VARIABLE)
    if said is not None:
        return seconds(said, TIMEOUT_VARIABLE), TIMEOUT_VARIABLE
    # The schema refuses one it cannot read; 3600.0 is a whole number to it, and here.
    setting = (project.setting("verify") or {}).get("timeout")
    if setting is not None:
        return seconds(setting, "paper.yaml's verify: timeout"), "paper.yaml"
    return TIMEOUT, say("the default")


def timed_out(script: str, limit: int, source: str) -> str:
    """What a script stopped at the limit says: the limit, what set it, how to raise it."""
    return say(
        "{script} did not finish within {limit} s ({source}) and was stopped. Raise the limit "
        "for this run with --timeout SECONDS, on this machine with {variable}, or for the "
        "project with `verify: {{timeout: SECONDS}}` in paper.yaml",
        script=script, limit=limit, source=source, variable=TIMEOUT_VARIABLE)  # fmt: skip


#: The version each program said, by program: asked once in a process.
_VERSIONS: dict[str, str | None] = {}
_VERSION = re.compile(r"\d+\.\d+\.\d+")
#: As `python --version` says it, with what a pre-release has after its numbers.
_PYTHON_VERSION = re.compile(r"\d+\.\d+\.\d+\S*")


def interpreter_of(runner: list[str], script: Path) -> tuple[str, str | None, str]:
    """The language, the version and the program that run `script` with `runner`. This Python
    is not asked; another one and an R are (`--version`), and a version one does not say is
    None."""
    if runner[0] == sys.executable:
        return "Python", platform.python_version(), sys.executable
    suffix = script.suffix.lower()
    if suffix not in R_SUFFIXES | PYTHON_SUFFIXES:
        return Path(runner[0]).stem, None, runner[0]
    language, version = (("R", _VERSION) if suffix in R_SUFFIXES
                         else ("Python", _PYTHON_VERSION))  # fmt: skip
    program = shutil.which(runner[0]) or runner[0]
    if program not in _VERSIONS:
        try:
            said = subprocess.run([program, "--version"], capture_output=True, text=True,
                                  encoding="utf-8", errors="replace", timeout=60, check=False)
            found = version.search(f"{said.stdout}\n{said.stderr}")
            _VERSIONS[program] = found.group(0) if found else None
        except (OSError, subprocess.SubprocessError):
            _VERSIONS[program] = None
    # As the runner holds it: the R named, made absolute, or "Rscript" as PATH finds it.
    return language, _VERSIONS[program], runner[0]


def renv_r_version(root: Path) -> str | None:
    """The R version `renv.lock` pins (`R$Version`), or None where there is none to read."""
    try:
        document = json.loads((Path(root) / "renv.lock").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    pinned = document.get("R") if isinstance(document, dict) else None
    version = pinned.get("Version") if isinstance(pinned, dict) else None
    return version if isinstance(version, str) and _VERSION.fullmatch(version) else None


def _major_minor(version: str) -> str:
    return ".".join(version.split(".")[:2])


#: Significant digits two floats must share to be the same result. An iterative fit's last
#: digits depend on the machine's linear algebra (CI on macOS found an adjusted ratio of
#: 3.844764571463991 where Linux had written 3.844764571464015), so exact equality made
#: every model a failed reproduction on another machine. Nine digits is far past anything a
#: paper prints, and the display, compared exactly, is what it prints.
RELATIVE_TOLERANCE = 1e-9


def _same(before: object, after: object) -> bool:
    """Equality that treats two NaNs as agreeing, and two floats sharing nine significant
    digits as the same value.

    `float('nan') == float('nan')` is False, so a results value that is legitimately NaN
    both on disk and on re-run was reported as a difference every single time — a permanent
    red that teaches an author to stop reading this command.
    """
    if isinstance(before, float) and isinstance(after, float):
        return (
            before == after
            or (before != before and after != after)
            or math.isclose(before, after, rel_tol=RELATIVE_TOLERANCE)
        )
    if isinstance(before, tuple) and isinstance(after, tuple) and len(before) == len(after):
        return all(_same(a, b) for a, b in zip(before, after, strict=True))
    return bool(before == after)


def _values_of(document: dict) -> dict[str, object]:
    """Value and display for every key, which is what a claim actually rests on.

    Table captions and column headers are included because they are rendered with the table
    and are claims like any other: a caption reading "the reporting odds ratio of 12.34
    (95% CI 8.00 to 19.00)" survived a hand-edited, re-signed fragment precisely because
    nothing here looked at it.
    """
    out: dict[str, object] = {}
    for key, spec in document.get("values", {}).items():
        out[key] = (spec.get("value"), spec.get("display"))
    for key, spec in document.get("tables", {}).items():
        out[f"<table {key} rows>"] = [list(row) for row in spec.get("rows", [])]
        out[f"<table {key} columns>"] = list(spec.get("columns", []))
        out[f"<table {key} caption>"] = spec.get("caption", "")
    return out


IGNORED_DIRS = ("build", ".git")

#: A Windows directory junction, as `os.lstat` reports it. Read from `stat` where it exists
#: so the constant is not silently wrong if it ever moves.
_MOUNT_POINT = getattr(stat, "IO_REPARSE_TAG_MOUNT_POINT", 0xA0000003)


def _is_junction(path: str) -> bool:
    """Is this a Windows directory junction?

    Not `os.path.isjunction`, which arrived in Python 3.12 — this project supports 3.10, and
    a guard that returns early on the oldest supported version is not a guard. The reparse
    tag it reads has been on `os.lstat` results since 3.8, and is absent on POSIX, where the
    answer is always no.

    Unreadable is *not* treated as a junction. Skipping what cannot be stat'd would drop a
    real directory out of the verified copy without saying so, and silent omission is the
    failure this whole command exists to avoid; `copytree` cannot walk it either, so it
    raises and the run reports that it could not stage a copy. A junction stats fine — that
    is the whole point of the tag — so nothing is lost by being strict here.
    """
    try:
        return getattr(os.lstat(path), "st_reparse_tag", 0) == _MOUNT_POINT
    except OSError:
        return False


def _skip(directory: str, names: list[str]) -> set[str]:
    """What `copytree` must not descend into: the build tree, .git, and any junction."""
    return {name for name in names if name in IGNORED_DIRS} | {
        name for name in names if _is_junction(os.path.join(directory, name))
    }


#: Output kept from a verified script. Enough to diagnose a failure, bounded because this
#: runs somebody else's analysis and a runaway loop printing to stdout should not become
#: this process's memory problem.
OUTPUT_CAP = 1 << 20


def _kill_tree(process: subprocess.Popen) -> None:
    """Kill the script and anything it started.

    `subprocess.run(timeout=)` kills the direct child only. An analysis is usually a
    launcher — Rscript starts R, a Python script starts a solver — so on timeout the child
    died, the grandchild kept the working directory alive, and `TemporaryDirectory` cleanup
    then failed on Windows with the tree still in use.
    """
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(process.pid)],
            capture_output=True,
            check=False,
            timeout=30,
        )
    else:
        import contextlib
        import signal

        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()


def _run(script: Path, cwd: Path, env: dict[str, str] | None, *, timeout: int = TIMEOUT,
         runner: list[str] | None = None) -> subprocess.CompletedProcess:
    """Run one analysis with `runner` (`runner_for`'s where none is given), with its output
    on disk and its children accounted for, stopped past `timeout` seconds.

    Pipes rather than files meant the reader was this process: a script printing steadily
    filled memory here, and a grandchild holding the pipe open kept `communicate()` waiting
    past the timeout it was supposed to enforce. Files have neither problem, and the cap is
    applied on the way back in.
    """
    command = [*(runner or runner_for(script)), str(script)]  # type: ignore[misc]
    group: dict = (
        {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP}
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = process_tree.start(command, cwd=cwd, stdout=out, stderr=err, env=env, **group)
        try:
            code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_tree(process)
            out.seek(0)
            err.seek(0)
            raise subprocess.TimeoutExpired(
                command,
                timeout,
                output=out.read(OUTPUT_CAP).decode("utf-8", "replace"),
                stderr=err.read(OUTPUT_CAP).decode("utf-8", "replace"),
            ) from None
        out.seek(0)
        err.seek(0)
        return subprocess.CompletedProcess(
            command,
            code,
            out.read(OUTPUT_CAP).decode("utf-8", "replace"),
            err.read(OUTPUT_CAP).decode("utf-8", "replace"),
        )


def verify(project, *, only: list[str] | None = None, rscript: str | None = None,
           timeout: int | None = None, not_run: Mapping[str, str] | None = None,
           env: Mapping[str, str] | None = None, python: str | None = None,
           package: Path | None = None) -> VerifyReport:
    """Re-run each analysis into a copy of the project and compare the fragments.

    The copy is what makes this safe to run on a project you care about: the analysis writes
    into the scratch tree, and the real `results/` is never touched. It also means an
    analysis that reads a relative path still finds its data.

    An R script runs with `rscript`, else the Rscript `RSCRIPT_VARIABLE` names, else the first
    on PATH; a Python script with `python`, else the Python `PYTHON_VARIABLE` names, else the
    one of the project's `.venv`, else this one. Where the project was opened from a `package`,
    no Python of that package runs. Each script may run for `time_limit`'s seconds. Each
    comparison says what ran its script.

    `not_run` names the fragments whose scripts are not run, each with why, and their files
    stay in the copy as they are, for a script that reads one; `env` is the environment each
    script runs in (`verify_package`).
    """
    not_run = not_run or {}
    limit, limit_from = time_limit(project, timeout)
    root = Path(project.root)
    results_dir = project.path("results")
    fragments = sorted(results_dir.glob("*.json")) if results_dir.exists() else []
    if not fragments:
        raise VerifyError(f"no results fragments in {results_dir}")

    report = VerifyReport(r_pinned=renv_r_version(project.root))
    if only:
        unknown = sorted(set(only) - {f.stem for f in fragments})
        if unknown:
            raise VerifyError(
                f"--only names no fragment: {', '.join(unknown)}. "
                f"Available: {', '.join(sorted(f.stem for f in fragments))}"
            )
    # A bad R or Python is refused before any script runs, where a script of its kind is among
    # those to run: refused at the first, the scripts sorted before it ran in full (round 2 of
    # #820).
    to_run = [fragment for fragment in fragments if fragment.name not in not_run]
    for named in _scripts_to_run(to_run, only, root):
        problem = named_problem(Path(named), rscript, python=python,
                                apart=None if package is None else (package, "the package"))
        if problem is not None:
            raise VerifyError(problem)

    # A neutral prefix. `manuscript-guard-verify-` put the literal string into the scratch
    # path, so an analysis needed no environment variable to know it was being verified —
    # `if 'manuscript-guard-verify-' in __file__` was enough. See the module docstring on
    # what this command can and cannot prove.
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch) / root.name
        try:
            # symlinks=True copies links instead of following them, which stops a symlink
            # pointing at the project from being re-copied at every level until the OS gives
            # up. It does *not* cover a Windows directory junction: `os.path.islink` is
            # False for one, `copytree` walks straight into it, and the recursion the
            # comment here claimed to have fixed was still reachable by any unprivileged
            # `mklink /J`. Junctions are skipped explicitly instead.
            shutil.copytree(root, work, symlinks=True, ignore=_skip)
        except (OSError, shutil.Error) as exc:
            raise VerifyError(f"could not stage a copy of the project: {exc}") from exc
        # Emptied rather than left in place, so a script that fails to write is not silently
        # compared against the copy of the file it was meant to produce.
        copied = work / results_dir.relative_to(root)
        kept = {copied / name for name in not_run}
        kept |= {path.with_name(path.name + ".sha256") for path in kept}
        for stale in sorted(copied.rglob("*"), reverse=True):
            if stale not in kept:
                stale.unlink() if stale.is_file() else stale.rmdir()

        # No MANUSCRIPT_GUARD_VERIFY here, and there must never be one: it told the analysis
        # it was being verified, and two lines then made the script honest under verification
        # and dishonest everywhere else.
        #
        # PYTHONDONTWRITEBYTECODE was set here for tidiness and was the same mistake in
        # miniature — `os.environ.get("PYTHONDONTWRITEBYTECODE")` is readable by the script
        # being checked, and it is not set in an ordinary run. The scratch tree is deleted
        # afterwards anyway, so the .pyc files it bought nothing to suppress.
        env = dict(os.environ) if env is None else dict(env)

        for fragment in fragments:
            on_disk = json.loads(fragment.read_text(encoding="utf-8"))
            named = on_disk.get("provenance", {}).get("generated_by")
            if only and fragment.stem not in only:
                report.skipped.append((fragment.name, "excluded by --only"))
                continue
            if fragment.name in not_run:
                report.skipped.append((fragment.name, not_run[fragment.name]))
                continue
            if not named:
                report.skipped.append((fragment.name, "no generated_by in its provenance"))
                continue
            harvested = on_disk.get("provenance", {}).get("harvested")
            harvested = harvested if isinstance(harvested, dict) else None
            if harvested is not None and isinstance(harvested.get("receipt"), dict):
                # Run where the data are, and not here: the receipt is the site's word for it,
                # and it is not a reproduction (DESIGN.md, "Outputs a script writes").
                held = harvested["receipt"]
                report.skipped.append((fragment.name, f"data held at {held.get('site')}; "
                                       f"receipt of {str(held.get('ran_at', ''))[:10]}"))
                continue

            elsewhere = _elsewhere(named, harvested, root)
            if elsewhere is not None:
                report.comparisons.append(Comparison(fragment.name, ran=False, error=say(
                    "{script} is on another computer, and is not looked for",
                    script=elsewhere)))  # fmt: skip
                continue
            script = work / named
            if not script.exists():
                report.comparisons.append(
                    Comparison(fragment.name, ran=False,
                               error=say("{script} does not exist", script=named))  # fmt: skip
                )
                continue
            runner = runner_for(script, rscript, python=python,
                                root=root if package is None else None)  # fmt: skip
            if runner is None:
                report.skipped.append(
                    (fragment.name, f"no runner for {script.suffix} on this machine")
                )
                continue
            ran_with = interpreter_of(runner, script)

            if harvested is not None:
                # Deleted first, so that the output compared is the one this run wrote and
                # not the copy of the one harvested.
                (work / str(harvested.get("output", ""))).unlink(missing_ok=True)
            ran = partial(_with_interpreter, report, ran_with)
            try:
                finished = _run(script, work, env, timeout=limit, runner=runner)
            except subprocess.TimeoutExpired:
                ran(Comparison(fragment.name, ran=False,
                               error=timed_out(named, limit, limit_from)))  # fmt: skip
                continue
            except (OSError, subprocess.SubprocessError) as exc:
                ran(Comparison(fragment.name, ran=False,
                               error=say("{script} could not run: {error}", script=named,
                                         error=str(exc))))  # fmt: skip
                continue
            if finished.returncode != 0:
                tail = cut((finished.stderr or finished.stdout or "").strip(), start=-400)
                ran(
                    Comparison(
                        fragment.name,
                        ran=False,
                        error=say("{script} exited {status}\n{output}", script=named,
                                  status=finished.returncode, output=tail),
                    )
                )
                continue

            if harvested is not None:
                ran(_reharvested(fragment.name, named, on_disk, work, harvested))
                continue
            produced = work / fragment.relative_to(root)
            if not produced.exists():
                ran(
                    Comparison(
                        fragment.name,
                        ran=False,
                        error=say("{script} ran but wrote no {file}", script=named,
                                  file=fragment.name),
                    )
                )
                continue

            rerun = json.loads(produced.read_text(encoding="utf-8"))
            compared = _compare(fragment.name, on_disk, rerun)
            compared.session = _other_session(on_disk, rerun)
            ran(compared)

    return report


def _scripts_to_run(fragments: list[Path], only: list[str] | None, root: Path) -> list[str]:
    """The scripts `verify` runs for `fragments`, by their paths from the root, as its loop
    passes them over: left out by `only`, naming none, run at a site its receipt names, or
    not there, which the run says as it did (round 3 of #820)."""
    named = []
    for fragment in fragments:
        if only and fragment.stem not in only:
            continue
        try:
            provenance = json.loads(fragment.read_text(encoding="utf-8")).get("provenance", {})
        except (OSError, ValueError, AttributeError):
            continue
        harvested = provenance.get("harvested") if isinstance(provenance, dict) else None
        if isinstance(harvested, dict) and isinstance(harvested.get("receipt"), dict):
            continue
        script = provenance.get("generated_by") if isinstance(provenance, dict) else None
        if (isinstance(script, str) and script and not other_computer(script, root)
                and (root / script).exists()):  # fmt: skip
            named.append(script)
    return named


def _elsewhere(script: object, harvested: dict | None, root: Path) -> str | None:
    """The first file on another computer that a fragment's re-run would ask for: the script,
    or, of an output harvested, that output and the script recorded as the one that writes it."""
    spec = (harvested or {}).get("spec")
    asked = (script, (harvested or {}).get("output"),
             spec.get("script") if isinstance(spec, dict) else None)  # fmt: skip
    return next((str(one) for one in asked if one and other_computer(str(one), root)), None)


def _with_interpreter(report: VerifyReport, interpreter: tuple[str, str | None, str],
                      comparison: Comparison) -> None:  # fmt: skip
    """`comparison`, said to have been run with `interpreter`, added to the report."""
    comparison.interpreter = interpreter
    report.comparisons.append(comparison)


def _other_session(on_disk: dict, rerun: dict) -> tuple[str, str, str] | None:
    """The language, the version the fragment on disk was written with and the re-run's,
    where the emitter recorded both (`provenance.session`) and they differ."""

    def said(document: dict) -> tuple[str, str] | None:
        session = (document.get("provenance") or {}).get("session")
        if not isinstance(session, dict):
            return None
        language, version = session.get("language"), session.get("version")
        if isinstance(language, str) and isinstance(version, str):
            return language, version
        return None

    was, now = said(on_disk), said(rerun)
    if was is None or now is None or was == now:
        return None
    return now[0], was[1], now[1]


def _reharvested(name: str, script: str, on_disk: dict, work: Path, harvested: dict
                 ) -> Comparison:  # fmt: skip
    """The output the re-run wrote, harvested by the entry the fragment records, against the
    fragment on disk. A run that wrote no output, or one the entry cannot read, is a re-run
    that failed."""
    from manuscript_guard.harvest import Entry, HarvestError
    from manuscript_guard.harvest.fragment import document_of

    output = work / str(harvested.get("output", ""))
    if not output.is_file():
        return Comparison(name, ran=False, error=say(
            "{script} ran but wrote no {file}", script=script,
            file=str(harvested.get("output"))))  # fmt: skip
    try:
        rerun = document_of(work, Entry.from_spec(harvested["spec"]), output, inputs=[])
    except (HarvestError, KeyError, TypeError) as exc:
        return Comparison(name, ran=False, error=say(
            "{file} as {script} wrote it again cannot be harvested: {error}",
            file=str(harvested.get("output")), script=script, error=str(exc)))  # fmt: skip
    return _compare(name, on_disk, rerun)


def _compare(name: str, on_disk: dict, rerun: dict) -> Comparison:
    before, after = _values_of(on_disk), _values_of(rerun)
    # A version is the software the run found, and a re-run on another machine finds its
    # own. Read from the re-run, which this command just made: a fragment edited to call a
    # result "software" does not turn its changed value into a note about the environment.
    software = {
        key for key, spec in rerun.get("values", {}).items() if spec.get("role") == "software"
    }
    agreed, differed, environment = [], [], []
    for key in sorted(set(before) & set(after)):
        if _same(before[key], after[key]):
            agreed.append(key)
        elif key in software:
            environment.append((key, before[key], after[key]))
        else:
            differed.append((key, before[key], after[key]))
    seeds = tuple(
        sorted(
            key
            for key, spec in rerun.get("values", {}).items()
            if spec.get("role") == "parameter" and "seed" in key.lower()
        )
    )
    return Comparison(
        fragment=name,
        seeds=seeds,
        agreed=tuple(agreed),
        differed=tuple(differed),
        environment=tuple(environment),
        only_on_disk=tuple(sorted(set(before) - set(after))),
        only_on_rerun=tuple(sorted(set(after) - set(before))),
    )


def to_report(result: VerifyReport) -> Report:
    """The findings, in the same shape every gate produces."""
    report = Report()
    for comparison in result.comparisons:
        if not comparison.ran:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="rerun-failed",
                    message=say("{fragment}: {error}", fragment=comparison.fragment,
                                error=comparison.error),
                    hint=_failed_hint(comparison),
                )
            )
            continue
        for key, was, now in comparison.differed:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="rerun-differs",
                    severity=FAIL,
                    message=say(
                        "{fragment}: {key} is {was} on disk, but re-running the analysis produced "
                        "{now}",
                        fragment=comparison.fragment, key=key, was=repr(was), now=repr(now)),
                    hint=_unseeded(comparison.seeds),
                )
            )
        for key, was, now in comparison.environment:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="rerun-other-software",
                    severity=WARN,
                    message=say(
                        "{fragment}: the re-run found {software} {now}, and the results on disk "
                        "were written with {was}",
                        fragment=comparison.fragment, software=key.removeprefix("software."),
                        now=str(now[1]), was=str(was[1])),
                    hint="the values agree or are reported above; the Methods name the version "
                    "on disk, so re-run the analysis where the paper's results are made",
                )
            )
        if comparison.session is not None:
            language, was, now = comparison.session
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="rerun-other-interpreter",
                    severity=WARN,
                    message=say(
                        "{fragment}: the re-run used {language} {now}, and the results on disk "
                        "were written with {language} {was}",
                        fragment=comparison.fragment, language=language, now=now, was=was),
                    hint=_other_interpreter_hint(language),
                )
            )
        for key in comparison.only_on_disk:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="rerun-missing-value",
                    message=say("{fragment}: {key} is on disk but the re-run did not produce it",
                                fragment=comparison.fragment, key=key),
                    hint="a value the analysis does not emit did not come from the analysis",
                )
            )
        for key in comparison.only_on_rerun:
            report = report.with_findings(
                Finding(
                    gate=GATE,
                    code="rerun-extra-value",
                    severity=WARN,
                    message=say("{fragment}: the re-run produced {key}, which is not on disk",
                                fragment=comparison.fragment, key=key),
                    hint="the fragment on disk is older than the analysis; re-run it",
                )
            )
    report = report.with_findings(*_not_locked(result))
    return report.with_counts(
        fragments_rerun=len(result.comparisons),
        values_reproduced=sum(len(c.agreed) for c in result.comparisons),
        fragments_skipped=len(result.skipped),
    )


def _unseeded(seeds: tuple[str, ...]) -> str:
    """What to try when a re-run differs, by whether the analysis declares a seed."""
    if seeds:
        return say(
            "either the fragment was edited after it was written, or the analysis is not "
            "deterministic although it declares {seeds}: check that every random draw takes that "
            "seed",
            seeds=seeds,
        )
    return (
        "either the fragment was edited after it was written, or the analysis is not "
        "deterministic, and it declares no seed: declare one with the emitter's "
        '`parameter("seed", ...)`, give it to every random draw, and try again'
    )


def _failed_hint(comparison: Comparison) -> str:
    """What to do about a script that did not run to its end. Where nobody named a Python, that
    is often a Python other than the analysis's."""
    if comparison.interpreter is not None and comparison.interpreter[0] == "Python":
        return say(
            "it ran with {program}: where the analysis uses another Python, name that one by "
            "--python PATH or {variable}. An analysis that cannot be re-run cannot be verified, "
            "which is worth knowing whether or not anything was tampered with",
            program=comparison.interpreter[2], variable=PYTHON_VARIABLE)  # fmt: skip
    return ("an analysis that cannot be re-run cannot be verified; that is "
            "worth knowing regardless of whether anything was tampered with")


def _other_interpreter_hint(language: str) -> str:
    """How to re-run with the interpreter the results were written with."""
    if language == "R":
        return say("the values agree or are reported above; name the R the results were written "
                   "with by --rscript PATH or {variable}, and run verify again",
                   variable=RSCRIPT_VARIABLE)  # fmt: skip
    if language == "Python":
        return say("the values agree or are reported above; name the Python the results were "
                   "written with by --python PATH or {variable}, and run verify again",
                   variable=PYTHON_VARIABLE)  # fmt: skip
    return ("the values agree or are reported above; run verify with the interpreter the "
            "results were written with")


def _not_locked(result: VerifyReport) -> list[Finding]:
    """A warning for each R that ran other, by major and minor version, than the one
    renv.lock pins: renv keeps its library by R's major and minor version, so the packages
    the lockfile records are not the ones that R loads."""
    if result.r_pinned is None:
        return []
    pinned = _major_minor(result.r_pinned)
    others = sorted({(c.interpreter[1], c.interpreter[2]) for c in result.comparisons
                     if c.interpreter and c.interpreter[0] == "R" and c.interpreter[1]
                     and _major_minor(c.interpreter[1]) != pinned})  # fmt: skip
    return [
        Finding(
            gate=GATE,
            code="rerun-r-not-locked",
            severity=WARN,
            message=say("renv.lock pins R {pinned}, and the re-run used R {version} ({program})",
                        pinned=result.r_pinned, version=version, program=program),
            hint=say(
                "renv's library is kept by R's major and minor version, so this R did not load "
                "the packages renv.lock records; name an R {version} by --rscript PATH or "
                "{variable}", version=pinned, variable=RSCRIPT_VARIABLE),
        )
        for version, program in others
    ]


def _ran_with(comparison: Comparison) -> str:
    """What ran a comparison's script, as the report prints it: "R 4.6.1 (Rscript)"."""
    language, version, program = comparison.interpreter  # type: ignore[misc]
    named = f"{language} {version}" if version else f"{language}, version unknown"
    return f"{named} ({program})"


def render(result: VerifyReport, root: Path) -> str:
    lines = [to_report(result).render(root)]
    for comparison in result.comparisons:
        if comparison.interpreter is not None:
            lines.append(f"  [RAN] {comparison.fragment}: with {_ran_with(comparison)}")
    for name, why in result.skipped:
        lines.append(f"  [SKIP] {name}: {why}")
    reproduced = sum(len(c.agreed) for c in result.comparisons)
    # A version other on this machine is no reproduction and no failure, and is counted
    # among the values all the same (round 2 of #306).
    total = reproduced + sum(len(c.differed) + len(c.environment) for c in result.comparisons)
    lines.append("")
    if total:
        lines.append(f"{reproduced}/{total} values reproduced by re-running the analysis.")
    if result.skipped:
        lines.append(
            f"{len(result.skipped)} fragment(s) not verified. Nothing was checked for those, "
            f"which is different from their having passed."
        )
    return "\n".join(lines)


__all__ = ["Comparison", "VerifyError", "VerifyReport", "render", "to_report", "verify"]
