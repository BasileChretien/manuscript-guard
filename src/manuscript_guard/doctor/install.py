"""`doctor --install`: the plan carried out, once the person has typed yes.

Nothing runs before that yes, typed at the prompt `--install` shows. Where no terminal is
attached (a script, a CI job), or nothing answers the prompt (an input that ends, as NUL does on
Windows, or Ctrl-C), it refuses and leaves the commands printed for the person to run. It
cannot tell a person from a program that types at a terminal: `next` gives the step to the
author, and an agent is not to answer it (docs/design/known-gaps.md).

The package manager's command runs as printed, with the person's terminal its own, so that
winget's and apt's progress shows and sudo asks its password itself. Each command has a
time limit, long, since a LaTeX distribution is gigabytes, and on Windows is ended where doctor
is (`process_tree.run`). R's packages are installed by R, once R is there: where winget has
just installed it, R is found where its installer put it.
Better BibTeX's file is fetched from its latest release on GitHub, the address read from
GitHub's own description of that release and held to the project's release folder, its
SHA-256 held to the one that description gives, and saved to the Downloads folder, or the home
folder where there is none, beside any file already there; Zotero's Plugins window is the
person's to drop it on.

Where the desktop app asks, through `serve`, there is no terminal, and the yes comes tied to the
plan the person was shown (`choosing`): `install` is then told it is `agreed`.

The updates run after the installs, with the same limit. An update can say it failed when it
did not: on Windows, uv could not copy a program's launcher that a running session held open,
though the package beneath it was updated and the launcher was the same file. So where one
says it failed, doctor asks again which programs are out of date and says what is now current
and what is not, rather than trusting either the exit code or its own first answer.
"""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard import process_tree
from manuscript_guard.doctor.pieces import BETTER_BIBTEX_RELEASES, BY_KEY
from manuscript_guard.doctor.planning import Plan

#: Seconds one package manager's command may run: MacTeX alone is several gigabytes.
INSTALL_LIMIT = 4 * 3600
#: Seconds R may take to install its packages, building from source where it must.
R_INSTALL_LIMIT = 3600
RELEASE_API = "https://api.github.com/repos/retorquere/zotero-better-bibtex/releases/latest"
RELEASE_FOLDER = "https://github.com/retorquere/zotero-better-bibtex/releases/download/"
XPI = re.compile(r"zotero-better-bibtex-[0-9][0-9A-Za-z.\-]*\.xpi")
#: A zip file's first four bytes: an .xpi is a zip.
ZIP = b"PK\x03\x04"
YES = ("y", "yes")


class NotFetched(Exception):
    """Better BibTeX's file could not be fetched, in a sentence."""


def actions(plan: Plan) -> list[str]:
    """What `--install` would do, a line each, as the person is shown before the yes."""
    said = [f"run: {' '.join(argv)}" for argv in plan.commands]
    said += [f"update: {' '.join(argv)}" for argv in plan.updates]
    if plan.r_code:
        said.append("install R's packages, in R: " + plan.r_code)
    if plan.better_bibtex:
        said.append("download Better BibTeX's latest .xpi from GitHub to your Downloads "
                    "folder, or your home folder where there is none")
    return said


@dataclass(frozen=True)
class Fetched:
    """Where Better BibTeX's file was saved, and whether it was held to a SHA-256 GitHub gave;
    where GitHub gives none, only its being a zip file was checked."""

    path: Path
    checked: bool


def fetch_better_bibtex(folder: Path, transport=None) -> Fetched:
    """The latest release's .xpi, saved in `folder`; `NotFetched` where it cannot be."""
    from manuscript_guard.lookup import download
    from manuscript_guard.lookup.http import NoAnswer

    transport = transport or download.session()
    try:
        release = download.get(RELEASE_API, transport, accept="application/vnd.github+json")
        if release.status != 200:
            raise NotFetched(f"GitHub answered {release.status} for Better BibTeX's release")
        assets = json.loads(release.body).get("assets") or []
        wanted = [asset for asset in assets
                  if isinstance(asset, dict) and XPI.fullmatch(str(asset.get("name")))
                  and str(asset.get("browser_download_url", "")).startswith(RELEASE_FOLDER)]
        if len(wanted) != 1:
            raise NotFetched("the latest release does not hold one zotero-better-bibtex .xpi")
        name, url = str(wanted[0]["name"]), str(wanted[0]["browser_download_url"])
        digest = str(wanted[0].get("digest") or "")
        fetched = download.get(url, transport, accept="application/octet-stream")
    except NoAnswer as exc:
        raise NotFetched(str(exc)) from None
    except (ValueError, AttributeError) as exc:
        raise NotFetched(f"GitHub's description of the release cannot be read ({exc})") from None
    if fetched.status != 200 or not fetched.body.startswith(ZIP):
        raise NotFetched(f"{name} did not come back as a plugin file (status {fetched.status})")
    sha = digest.removeprefix("sha256:").lower() if digest.startswith("sha256:") else None
    if sha is not None and hashlib.sha256(fetched.body).hexdigest() != sha:
        raise NotFetched(f"{name} is not the file GitHub's description of the release names: "
                         "its SHA-256 differs")  # fmt: skip
    return Fetched(_saved(folder, name, fetched.body), sha is not None)


def _saved(folder: Path, name: str, body: bytes) -> Path:
    """`body` in `folder` as `name`: where a file of that name holds it already, that file;
    where one holds something else, it is left as it is and `body` goes beside it, numbered
    as a browser numbers a second download of the same name."""
    target = folder / name
    number = 0
    while target.exists():
        if target.is_file() and target.read_bytes() == body:
            return target
        number += 1
        target = folder / f"{Path(name).stem} ({number}){Path(name).suffix}"
    target.write_bytes(body)
    return target


def downloads_folder(home: Path) -> Path:
    folder = home / "Downloads"
    return folder if folder.is_dir() else home


def _ran(argv, run: Callable, limit: int, out: Callable) -> bool:
    # Each update is a command of its own, so the one that did not work is named; R's code is
    # not repeated.
    said = "" if "-e" in argv else f": {' '.join(argv)}"
    try:
        done = run(list(argv), timeout=limit, check=False)
    except subprocess.TimeoutExpired:
        out(f"  stopped: {argv[0]} did not finish in {limit // 60} minutes{said}")
        return False
    except OSError as exc:
        # Under Codex's Windows sandbox winget would not start (2026-12-16).
        out(f"  {argv[0]} could not be run: {exc.strerror or exc}{said}. An agent's sandbox "
            "may not start it: run it in a terminal of your own")
        return False
    if done.returncode != 0:
        out(f"  {argv[0]} exited {done.returncode}{said}")
    return done.returncode == 0


def _updated(plan: Plan, run: Callable, out: Callable, recheck: Callable[[], dict] | None) -> bool:
    """Run the updates; where one says it failed, ask again what is out of date."""
    from manuscript_guard.doctor.versions import CURRENT, OUTDATED, label

    if all([_ran(argv, run, INSTALL_LIMIT, out) for argv in plan.updates]):
        out("A program that was open while it was updated, a Claude session among them, keeps "
            "the old version until it is restarted.")
        return True
    if recheck is None:
        return False
    now = recheck()
    state = {key: now[key].state if key in now else None for key in plan.updated}
    current = [key for key, said in state.items() if said == CURRENT]
    still = [key for key, said in state.items() if said == OUTDATED]
    unknown = [key for key, said in state.items() if said not in (CURRENT, OUTDATED)]
    if current:
        out(f"Asked again, these are now up to date: {', '.join(map(label, current))}. A "
            "program that was open while it was updated, a Claude session among them, keeps "
            "the old version until it is restarted.")
    if still:
        out(f"Still out of date: {', '.join(map(label, still))}.")
    if unknown:
        out(f"Asked again, no answer came for: {', '.join(map(label, unknown))}; run "
            "`manuscript-guard doctor` later to see whether they were updated.")
    return not still and not unknown


def install(plan: Plan, *, home: Path, ask: Callable[[str], str] = input,
            terminal: Callable[[], bool] = lambda: sys.stdin.isatty(),
            run: Callable = process_tree.run, find_rscript: Callable[[], str | None],
            transport=None, out: Callable = print, err: Callable | None = None,
            recheck: Callable[[], dict] | None = None, agreed: bool = False) -> int:
    """Carry out `plan` after the person's yes: 0 where everything it ran worked, 1 where
    something failed or the person said no, 2 where there is no terminal to ask at or nothing
    answers the question. `recheck` says again which programs are out of date
    (`versions.check`), for an update that says it failed. `agreed`: they have said yes to
    this plan in the app, so nothing is asked."""
    err = err or (lambda text: print(text, file=sys.stderr))
    if plan.empty:
        out("Nothing for doctor to install here: what is left is said above, a step each.")
        return 0
    if not agreed and not terminal():
        err("manuscript-guard doctor: --install asks you to type yes, at a terminal, and "
            "none is attached here; run it yourself in a terminal, or run the commands above")
        return 2
    out("manuscript-guard doctor --install will:")
    for line in actions(plan):
        out(f"  - {line}")
    try:
        answer = "yes" if agreed else ask(
            "Type yes to go on, anything else to stop: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        out("")
        out("Nothing was installed: no answer came. Run it yourself in a terminal, or run the "
            "commands above.")
        return 2
    if answer not in YES:
        out("Nothing was installed.")
        return 1
    worked = all([_ran(argv, run, INSTALL_LIMIT, out) for argv in plan.commands])
    if plan.updates:
        worked = _updated(plan, run, out, recheck) and worked
    if plan.r_code:
        rscript = find_rscript()
        if rscript:
            # As `setup.tools.ask_r` asks it, so that the library they go to is the one
            # doctor then looks in.
            worked = _ran((rscript, "--vanilla", "-e", plan.r_code), run, R_INSTALL_LIMIT,
                          out) and worked
        else:
            out("R is not found yet: open a new terminal, then run `manuscript-guard doctor "
                "--install` again for R's packages.")
            worked = False
    if plan.better_bibtex:
        folder = downloads_folder(home)
        if folder == home:
            out(f"There is no Downloads folder in {home}, so Better BibTeX goes in {home} "
                "itself.")
        try:
            fetched = fetch_better_bibtex(folder, transport)
            if not fetched.checked:
                out("GitHub gives no SHA-256 for Better BibTeX's file, so only that it is a "
                    "zip file was checked.")
            out(f"Better BibTeX saved as {fetched.path}. In Zotero, open Tools > Plugins and "
                "drag that file onto the window.")
        except (NotFetched, OSError) as exc:
            out(f"Better BibTeX could not be fetched ({exc}); "
                f"{BY_KEY['better-bibtex'].by_hand[0][1]} Its page: {BETTER_BIBTEX_RELEASES}")
            worked = False
    out("Ask doctor again to see what is left." if agreed else
        "Open a new terminal and run `manuscript-guard doctor` to see what is left: a program "
        "just installed is on the PATH of a new terminal, not of this one.")
    return 0 if worked else 1
