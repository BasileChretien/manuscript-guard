"""G1: a key, or a path on the author's computer, in a script git tracks.

`package` and `deposit` read every file they would send (`manuscript_guard.sent`). A key in a
script is out of the author's hands well before that, as soon as the commit is pushed, so
`check` reads the scripts git tracks in the project, and the files that set the environment
(`.env`, `.Renviron`, `.Rprofile`), at every stage (Basile, 2026-12-02):

- a key, token, password or private key fails (`key-in-script`), named by its file, its line
  and its kind, never itself; nobody signs it off;
- a path on the author's own computer warns (`absolute-path-in-script`), once for each
  script.

Where the project is no repository, the scripts of `analysis/` and `figures/` are read, as a
package takes them. Data files are not read here, so that `check` stays quick; a shared data
file is read for keys and identifiers by `package` and `deposit`.
"""

from __future__ import annotations

import os
import subprocess
from io import BytesIO
from pathlib import Path

from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import Report
from manuscript_guard.sent import key_findings, path_finding
from manuscript_guard.sent.paths import is_script

#: How long git may take to list the files it tracks.
GIT_SECONDS = 10
#: The largest script read: past it a file is no script a person wrote.
LARGEST = 4 << 20
#: Files that set the environment a script reads its keys from, by their names.
ENVIRONMENT = frozenset({".env", ".renviron", ".rprofile", ".netrc", ".pgpass", "secrets.toml",
                         "secrets.yaml", "secrets.yml", "credentials.json"})  # fmt: skip


def _tracked(root: Path) -> list[str] | None:
    """The files git tracks under `root`, from it, or None where it is no repository or git
    could not be asked."""
    try:
        done = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "-c", "core.quotepath=off", "ls-files", "-z"],
            cwd=root, capture_output=True, encoding="utf-8", errors="replace",
            timeout=GIT_SECONDS, check=False, env={**os.environ, "LC_ALL": "C"},
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    return [name for name in done.stdout.split("\0") if name]


def _walked(project: Project) -> list[str]:
    found = []
    for name in ("analysis", "figures"):
        folder = project.path(name)
        if not folder.is_dir():
            continue
        for current, directories, files in os.walk(folder):
            directories[:] = [d for d in directories if not d.startswith(".")
                              and d not in ("__pycache__", "renv", "node_modules")]  # fmt: skip
            for file in files:
                try:
                    found.append((Path(current) / file).relative_to(project.root).as_posix())
                except ValueError:
                    continue
    return found


def _read(name: str) -> bool:
    lowered = name.rsplit("/", 1)[-1].lower()
    return is_script(name) or lowered in ENVIRONMENT or lowered.endswith(".env")


def check_sent_scripts(project: Project) -> Report:
    """A failure for each key, and a warning for each script naming a path on the author's
    computer, in the scripts git tracks."""
    names = _tracked(project.root)
    names = _walked(project) if names is None else names
    findings = []
    for name in sorted(n for n in names if _read(n)):
        path = project.root / name
        try:
            if not path.is_file() or path.is_symlink() or path.stat().st_size > LARGEST:
                continue
            data = path.read_bytes()
        except OSError:
            continue
        if b"\0" in data[:8192]:
            continue
        findings += key_findings("G1", "key-in-script", name, path,
                                 lambda data=data: BytesIO(data))
        if is_script(name):
            said = path_finding("G1", "absolute-path-in-script", name, path,
                                data.decode("utf-8", errors="replace"))  # fmt: skip
            findings += [said] if said else []
    return Report(tuple(findings))


__all__ = ["check_sent_scripts"]
