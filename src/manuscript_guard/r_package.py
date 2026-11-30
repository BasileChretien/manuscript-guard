"""The R emitter's version: the one this release was made with, and the copies a project has.

The R package `manuscriptguard` is installed apart from this one and updates when somebody
installs it again. A copy older than the command line tool lacks what the tool and its skills
name, and an analysis found that out when a script failed (the bisphosphonates paper, 2026-11-25,
#807: no `control()`, no `dataset()`, no `step()`). Every copy said `0.1.0`, so nothing could
tell them apart. The package now has a number of its own, the release in which it last changed
(`data/r_package.json`, held to `r/manuscriptguard` by `tests/test_r_package.py`), and the
emitter writes it into each results file.

A copy is found by its DESCRIPTION, in the libraries R keeps its packages in, and R is not run:
`check` runs at the end of every turn, and an R to start each time would be the longest part
of it. Where none is found, nothing is said.
"""

from __future__ import annotations

import json
import os
import re
import sys
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path

#: The package's name, which its fragments give as the tool that wrote them.
NAME = "manuscriptguard"
#: Names the libraries to look in, in place of R's own; empty, none is looked in.
LIBRARIES = "MANUSCRIPT_GUARD_R_LIBRARIES"
INSTALL = ('remotes::install_github("BasileChretien/manuscript-guard", '
           'subdir = "r/manuscriptguard")')  # fmt: skip

_VERSION_LINE = re.compile(r"(?m)^Version:[ \t]*(\S+)[ \t]*\r?$")
#: Scripts R runs. A `.qmd` may be Python's too, and counts where an R fragment says so.
_R_SUFFIXES = frozenset({".r", ".rmd"})


@dataclass(frozen=True)
class Copy:
    """An installed copy of the package: its version, and the folder that holds it."""

    version: str
    folder: Path


@lru_cache(maxsize=1)
def shipped() -> str:
    """The R package's version in the release this is."""
    record = resources.files("manuscript_guard").joinpath("data", "r_package.json")
    return str(json.loads(record.read_text(encoding="utf-8"))["version"])


def number(version: object) -> tuple[int, ...] | None:
    """A version as numbers to order, or None for one that is not plain dotted digits."""
    if not isinstance(version, str) or not re.fullmatch(r"\d+(?:\.\d+)*", version.strip()):
        return None
    return tuple(int(part) for part in version.strip().split("."))


def older(version: object) -> bool:
    """Whether a copy of this version is older than the one shipped. One whose version cannot
    be read is not said to be."""
    have, wanted = number(version), number(shipped())
    return have is not None and wanted is not None and have < wanted


def _named(env: Mapping[str, str]) -> list[Path]:
    """The libraries the environment names. A pattern R fills in (`%V`) is left out."""
    folders: list[Path] = []
    for variable in ("R_LIBS", "R_LIBS_USER", "R_LIBS_SITE"):
        folders += [Path(one).expanduser() for one in env.get(variable, "").split(os.pathsep)
                    if one.strip() and "%" not in one]  # fmt: skip
    return folders


def _usual(env: Mapping[str, str], home: Path) -> Iterator[Path]:
    """Where R puts packages: the person's library and the machine's, for each version of R."""
    if sys.platform == "win32":
        for base in (env.get("LOCALAPPDATA"), env.get("R_USER"), str(home / "Documents")):
            if base:
                yield from sorted(Path(base).glob("R/win-library/*"))
        for base in (env.get("ProgramFiles"), env.get("R_HOME")):
            if base:
                yield from sorted(Path(base).glob("R/R-*/library"))
                yield Path(base) / "library"
        return
    if sys.platform == "darwin":
        yield from sorted(home.glob("Library/R/*/library"))
        yield from sorted(home.glob("Library/R/*/*/library"))
        yield from sorted(Path("/Library/Frameworks/R.framework/Versions").glob(
            "*/Resources/library"))  # fmt: skip
        return
    yield from sorted(home.glob("R/*-library/*"))
    for folder in ("/usr/local/lib/R/site-library", "/usr/lib/R/site-library",
                   "/usr/local/lib/R/library", "/usr/lib/R/library"):  # fmt: skip
        yield Path(folder)


def libraries(root: Path, env: Mapping[str, str] | None = None) -> list[Path]:
    """The folders a copy of the package may be in, for the project at `root`: its own `renv`
    library alone where that holds one, and otherwise the libraries R looks in."""
    env = os.environ if env is None else env
    if LIBRARIES in env:
        return [Path(one) for one in env[LIBRARIES].split(os.pathsep) if one.strip()]
    renv = [found.parent.parent for found in
            sorted((root / "renv" / "library").glob(f"**/{NAME}/DESCRIPTION"))]  # fmt: skip
    if renv:
        return renv
    return [*_named(env), *_usual(env, Path.home())]


def _copy_in(library: Path) -> Copy | None:
    folder = library / NAME
    try:
        text = (folder / "DESCRIPTION").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    found = _VERSION_LINE.search(text)
    return Copy(found.group(1), folder) if found and number(found.group(1)) else None


def newest(root: Path, env: Mapping[str, str] | None = None) -> Copy | None:
    """The newest installed copy of the package, over the versions of R that have one: which R
    runs the analysis is not known here, so an older copy beside a newer one is not said."""
    copies = [copy for copy in map(_copy_in, libraries(root, env)) if copy is not None]
    return max(copies, key=lambda copy: number(copy.version) or (), default=None)


def in_r(analysis: Path, tools: Iterator[object] | list[object]) -> bool:
    """Whether the analysis is R's, some of it at least: a script R runs, or a fragment the R
    emitter wrote (`tools`, each fragment's name of the tool that wrote it)."""
    if any(tool == NAME for tool in tools):
        return True
    return analysis.is_dir() and any(
        path.suffix.lower() in _R_SUFFIXES for path in analysis.rglob("*") if path.is_file()
    )


def older_copy(root: Path, env: Mapping[str, str] | None = None) -> str | None:
    """A clause saying the installed package is older than the one shipped, or None."""
    copy = newest(root, env)
    if copy is None or not older(copy.version):
        return None
    return (f"the R package {NAME} installed on this computer is {copy.version} "
            f"({copy.folder.as_posix()}), and this manuscript-guard was released with "
            f"{shipped()}")  # fmt: skip
