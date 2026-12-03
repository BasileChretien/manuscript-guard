"""Paths on the author's own computer, written into a script that would be sent.

A script that reads `C:/Users/jane/study/data.csv` runs on Jane's computer and nowhere
else, and tells everyone who reads it her account's name. What is read, in the text of a
script, its comments among them:

- a home folder, wherever it stands: `C:\\Users\\<name>\\`, `C:/Users/<name>/`,
  `/home/<name>/`, `/Users/<name>/`, but not a folder every computer has
  (`C:/Users/Public`, `/Users/Shared`), one a container gives everyone (`/home/rstudio/`,
  `/home/jovyan/`), nor one that stands for anybody's (`/home/user/`, `/Users/<you>/`);
- in a quoted string, a path from a drive's root, `"D:/data/raw.csv"`, or a share of the
  network, `"\\\\server\\share"`, but not a folder of the system's own (`C:/Program Files`,
  `C:/Windows`), which the script names as where a program is;
- `setwd()` and `os.chdir()` to such a path, or to one under `~`.

A warning, one for each script, that says how many and the first line, and never the path
(Basile, 2026-12-02). What the path names is the author's to see in their own file.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

#: The suffixes of the files read for paths: code, and what pins the packages a script runs
#: with, where an installed package's own folder is written.
SCRIPT_SUFFIXES = frozenset({
    ".py", ".r", ".rmd", ".qmd", ".rnw", ".ipynb", ".jl", ".m", ".do", ".ado", ".sas", ".sps",
    ".sql", ".sh", ".bash", ".zsh", ".ps1", ".bat", ".cmd", ".mk", ".smk", ".nf", ".wdl",
    ".js", ".ts", ".stan", ".bug", ".jags", ".lock", ".toml", ".cfg", ".ini",
})  # fmt: skip
#: Files read for paths by their whole name, what pins packages or runs the steps.
SCRIPT_NAMES = frozenset({"requirements.txt", "environment.yml", "environment.yaml",
                          "makefile", "snakefile", "dockerfile", "description", "renv.lock",
                          "pipfile", "justfile", "_targets.r"})  # fmt: skip

_SEP = r"(?:\\\\|\\|/)"
#: Folders under `Users` or `home` that every computer has (Windows' `Public`, the Mac's
#: `Shared`), that a container gives everyone (rocker's `rstudio`, Binder's `jovyan`, a
#: runner's), or that stand for anybody's.
_ANYBODY = (r"(?:Public|Default|Default User|All Users|Shared|user|username|USERNAME|name|"
            r"you|me|runner|rstudio|jovyan|<[^>]*>|\$\w+|\$\{[^}]*\}|%\w+%|\{[^}]*\}|"
            r"\.\.\.|x+|X+)")
_HOME_WINDOWS = re.compile(
    r"(?<![A-Za-z0-9])[A-Za-z]:" + _SEP + r"(?:Users|Documents and Settings)" + _SEP
    + r"(?!" + _ANYBODY + r"(?:" + _SEP + r"|[\"'`\s]|$))[^\\/\"'`\s<>|*?]+"
)
_HOME_UNIX = re.compile(
    r"(?<![\w.:~/\\-])/(?:home|Users)/(?!" + _ANYBODY + r"(?:/|[\"'`\s]|$))[A-Za-z0-9._-]+"
)
#: A path from a drive's root or a share's, as a quoted string begins it, `file:///` before
#: it or not; a folder of the system's own is no folder of the author's.
_SYSTEM = r"(?:Program Files|Program Files \(x86\)|ProgramData|Windows|rtools\d*|Rtools\d*)"
_QUOTED_ROOT = re.compile(
    r"(?<![A-Za-z0-9])[rRbBfFuU]?[\"'`](?:file:/{2,3})?(?:[A-Za-z]:" + _SEP + r"(?!(?i:"
    + _SYSTEM + r")(?:" + _SEP + r"|[\"'`]))[A-Za-z0-9_$~-]{2}[A-Za-z0-9_.$~ -]*"
    + r"|\\\\\\\\?[A-Za-z0-9_.-]+\\\\?\\[A-Za-z0-9$_.-]+)"
)
_CHDIR = re.compile(r"\b(?:setwd|os\.chdir|chdir)\s*\(\s*[rR]?[\"'`]\s*~")


@dataclass(frozen=True)
class Paths:
    """The paths of one script: how many lines name one, and the first."""

    count: int
    first: int


def is_script(name: str) -> bool:
    lowered = name.rsplit("/", 1)[-1].lower()
    return lowered in SCRIPT_NAMES or any(lowered.endswith(s) for s in SCRIPT_SUFFIXES) or \
        (lowered.startswith("requirements") and lowered.endswith(".txt"))  # fmt: skip


def paths_in(text: str) -> Paths | None:
    """The lines of a script that name a path on the author's computer, or None."""
    lines = [number for number, line in enumerate(text.split("\n"), 1)
             if _HOME_WINDOWS.search(line) or _HOME_UNIX.search(line)
             or _QUOTED_ROOT.search(line) or _CHDIR.search(line)]  # fmt: skip
    return Paths(len(lines), lines[0]) if lines else None


__all__ = ["Paths", "SCRIPT_NAMES", "SCRIPT_SUFFIXES", "is_script", "paths_in"]
