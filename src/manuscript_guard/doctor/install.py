"""`doctor --install`: the plan carried out, once the person has typed yes.

Nothing runs before that yes, and the yes is typed at a terminal: with no terminal to ask at
(an agent's shell, a script, a CI job) it refuses, and the commands are printed for the
person to run. So an agent can show what would be installed and never install it.

The package manager's command runs as printed, with the person's terminal its own, so that
winget's and apt's progress shows and sudo asks its password itself. Each command has a
time limit, long, since a LaTeX distribution is gigabytes. R's packages are installed by R,
once R is there: where winget has just installed it, R is found where its installer put it.
Better BibTeX's file is fetched from its latest release on GitHub, the address read from
GitHub's own description of that release and held to the project's release folder, and saved
to the Downloads folder; Zotero's Plugins window is the person's to drop it on.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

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
    if plan.r_code:
        said.append("install R's packages, in R: " + plan.r_code)
    if plan.better_bibtex:
        said.append("download Better BibTeX's latest .xpi from GitHub to your Downloads folder")
    return said


def fetch_better_bibtex(folder: Path, transport=None) -> Path:
    """The latest release's .xpi, saved in `folder`; `NotFetched` where it cannot be."""
    from manuscript_guard.lookup import download
    from manuscript_guard.lookup.http import NoAnswer

    transport = transport or download.session()
    try:
        release = download.get(RELEASE_API, transport, accept="application/vnd.github+json")
        if release.status != 200:
            raise NotFetched(f"GitHub answered {release.status} for Better BibTeX's release")
        assets = json.loads(release.body).get("assets") or []
        wanted = [(asset.get("name"), asset.get("browser_download_url")) for asset in assets
                  if isinstance(asset, dict) and XPI.fullmatch(str(asset.get("name")))
                  and str(asset.get("browser_download_url", "")).startswith(RELEASE_FOLDER)]
        if len(wanted) != 1:
            raise NotFetched("the latest release does not hold one zotero-better-bibtex .xpi")
        name, url = wanted[0]
        fetched = download.get(url, transport, accept="application/octet-stream")
    except NoAnswer as exc:
        raise NotFetched(str(exc)) from None
    except (ValueError, AttributeError) as exc:
        raise NotFetched(f"GitHub's description of the release cannot be read ({exc})") from None
    if fetched.status != 200 or not fetched.body.startswith(ZIP):
        raise NotFetched(f"{name} did not come back as a plugin file (status {fetched.status})")
    target = folder / name
    target.write_bytes(fetched.body)
    return target


def downloads_folder(home: Path) -> Path:
    folder = home / "Downloads"
    return folder if folder.is_dir() else home


def _ran(argv, run: Callable, limit: int, out: Callable) -> bool:
    try:
        done = run(list(argv), timeout=limit, check=False)
    except subprocess.TimeoutExpired:
        out(f"  stopped: {argv[0]} did not finish in {limit // 60} minutes")
        return False
    except OSError as exc:
        out(f"  {argv[0]} could not be run: {exc.strerror or exc}")
        return False
    if done.returncode != 0:
        out(f"  {argv[0]} exited {done.returncode}")
    return done.returncode == 0


def install(plan: Plan, *, home: Path, ask: Callable[[str], str] = input,
            terminal: Callable[[], bool] = lambda: sys.stdin.isatty(),
            run: Callable = subprocess.run, find_rscript: Callable[[], str | None],
            transport=None, out: Callable = print, err: Callable | None = None) -> int:
    """Carry out `plan` after the person's yes: 0 where everything it ran worked, 1 where
    something failed or the person said no, 2 where there is no terminal to ask at."""
    err = err or (lambda text: print(text, file=sys.stderr))
    if plan.empty:
        out("Nothing for doctor to install here: what is left is said above, a step each.")
        return 0
    if not terminal():
        err("manuscript-guard doctor: --install asks you to type yes, at a terminal, and "
            "none is attached here; run it yourself in a terminal, or run the commands above")
        return 2
    out("manuscript-guard doctor --install will:")
    for line in actions(plan):
        out(f"  - {line}")
    answer = ask("Type yes to go on, anything else to stop: ").strip().lower()
    if answer not in YES:
        out("Nothing was installed.")
        return 1
    worked = all([_ran(argv, run, INSTALL_LIMIT, out) for argv in plan.commands])
    if plan.r_code:
        rscript = find_rscript()
        if rscript:
            worked = _ran((rscript, "-e", plan.r_code), run, R_INSTALL_LIMIT, out) and worked
        else:
            out("R is not found yet: open a new terminal, then run `manuscript-guard doctor "
                "--install` again for R's packages.")
            worked = False
    if plan.better_bibtex:
        try:
            saved = fetch_better_bibtex(downloads_folder(home), transport)
            out(f"Better BibTeX saved as {saved}. In Zotero, open Tools > Plugins and drag "
                "that file onto the window.")
        except (NotFetched, OSError) as exc:
            out(f"Better BibTeX could not be fetched ({exc}); "
                f"{BY_KEY['better-bibtex'].by_hand[0][1]} Its page: {BETTER_BIBTEX_RELEASES}")
            worked = False
    out("Open a new terminal and run `manuscript-guard doctor` to see what is left: a program "
        "just installed is on the PATH of a new terminal, not of this one.")
    return 0 if worked else 1
