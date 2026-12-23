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

import contextlib
import json
import os
import re
import sys
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from pathlib import Path

from manuscript_guard.said import say

#: The package's name, which its fragments give as the tool that wrote them.
NAME = "manuscriptguard"
#: Names the libraries to look in, in place of R's own; empty, none is looked in.
LIBRARIES = "MANUSCRIPT_GUARD_R_LIBRARIES"
INSTALL = ('remotes::install_github("BasileChretien/manuscript-guard", '
           'subdir = "r/manuscriptguard")')  # fmt: skip
#: What every copy said before the package had a number of its own.
UNNUMBERED = "0.1.0"

_VERSION_LINE = re.compile(r"(?m)^Version:[ \t]*(\S+)[ \t]*\r?$")
#: Scripts R may run, and what one that writes results with the package holds.
_R_SUFFIXES = frozenset({".r", ".rmd", ".qmd"})
_USES_IT = re.compile(r"\b(?:manuscriptguard|mg_emitter)\b")
#: Folders of an analysis that hold other people's scripts.
_NOT_THE_ANALYSIS = frozenset({"renv", "packrat", "node_modules", "__pycache__"})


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


def installed_at(version: str) -> str:
    """The R command that installs the package as it was at this version, which is a release's,
    by its tag; or the current one, where the version is from before it had its own."""
    if version == UNNUMBERED or number(version) is None:
        return INSTALL
    return INSTALL[:-1] + f', ref = "v{version}")'


def number(version: object) -> tuple[int, ...] | None:
    """A version as numbers to order, or None for one that is not plain dotted digits. The
    zeros a version may end in or leave out, 0.3 and 0.3.0, say the same."""
    if not isinstance(version, str) or \
            not re.fullmatch(r"\d{1,9}(?:\.\d{1,9}){0,7}", version.strip()):  # fmt: skip
        return None
    parts = [int(part) for part in version.strip().split(".")]
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def older(version: object) -> bool:
    """Whether a copy of this version is older than the one shipped. One whose version cannot
    be read is not said to be."""
    have, wanted = number(version), number(shipped())
    return have is not None and wanted is not None and have < wanted


def _named(env: Mapping[str, str]) -> list[Path]:
    """The libraries the environment names. A pattern R fills in (`%V`) is left out."""
    folders: list[Path] = []
    for variable in ("R_LIBS", "R_LIBS_USER", "R_LIBS_SITE"):
        for one in env.get(variable, "").split(os.pathsep):
            if not one.strip() or "%" in one:
                continue
            with contextlib.suppress(RuntimeError):  # ~ of nobody this computer knows
                folders.append(Path(one).expanduser())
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
        if env.get("LOCALAPPDATA"):
            yield from sorted(Path(env["LOCALAPPDATA"]).glob("Programs/R/R-*/library"))
        return
    if sys.platform == "darwin":
        yield from sorted(home.glob("Library/R/*/library"))
        yield from sorted(home.glob("Library/R/*/*/library"))
        yield from sorted(Path("/Library/Frameworks/R.framework/Versions").glob(
            "*/Resources/library"))  # fmt: skip
        for brew in ("/opt/homebrew/lib/R", "/usr/local/lib/R"):
            yield from sorted(Path(brew).glob("*/site-library"))
        return
    yield from sorted(home.glob("R/*-library/*"))
    yield from sorted(Path("/opt/R").glob("*/lib/R/library"))
    for folder in ("/usr/local/lib/R/site-library", "/usr/lib/R/site-library",
                   "/usr/local/lib/R/library", "/usr/lib/R/library", "/usr/lib64/R/library",
                   "/usr/share/R/library"):  # fmt: skip
        yield Path(folder)


def libraries(root: Path, env: Mapping[str, str] | None = None) -> list[Path]:
    """The folders a copy of the package may be in, for the project at `root`: its own `renv`
    library where it uses renv, which looks in no other, and otherwise the libraries R looks
    in. An renv library is two or three folders under `renv/library`, by its platform, R's
    version and the machine, and is looked for there: the folders of a hundred packages are
    not walked at the end of every turn."""
    env = os.environ if env is None else env
    if LIBRARIES in env:
        return [Path(one) for one in env[LIBRARIES].split(os.pathsep) if one.strip()]
    if (root / "renv.lock").is_file() or (root / "renv" / "activate.R").is_file():
        kept = root / "renv" / "library"
        return sorted([*kept.glob("R-*/*"), *kept.glob("*/R-*/*")])
    return [*_named(env), *_usual(env, Path.home())]


def _copy_in(library: Path) -> Copy | None:
    folder = library / NAME
    try:
        text = (folder / "DESCRIPTION").read_text(encoding="utf-8", errors="replace")
    except (OSError, ValueError):  # ValueError: a library named with a NUL
        return None
    found = _VERSION_LINE.search(text)
    return Copy(found.group(1), folder) if found and number(found.group(1)) else None


def newest(root: Path, env: Mapping[str, str] | None = None) -> Copy | None:
    """The newest installed copy of the package, over the versions of R that have one: which R
    runs the analysis is not known here, so an older copy beside a newer one is not said."""
    copies = [copy for copy in map(_copy_in, libraries(root, env)) if copy is not None]
    return max(copies, key=lambda copy: number(copy.version) or (), default=None)


def _scripts(folder: Path) -> Iterator[Path]:
    """The scripts R may run under `folder`, hidden folders and other people's left out."""
    for here, inside, names in os.walk(folder):
        inside[:] = sorted(name for name in inside if not name.startswith(".")
                           and name not in _NOT_THE_ANALYSIS)  # fmt: skip
        yield from (Path(here) / name for name in sorted(names)
                    if os.path.splitext(name)[1].lower() in _R_SUFFIXES)  # fmt: skip


def in_r(analysis: Path, tools: Iterable[object]) -> bool:
    """Whether the analysis writes results with the R package, some of them at least: a script
    R may run names it, or it wrote a fragment (`tools`, the name each fragment gives)."""
    if any(tool == NAME for tool in tools):
        return True
    for script in _scripts(analysis):
        try:
            if _USES_IT.search(script.read_text(encoding="utf-8", errors="replace")):
                return True
        except OSError:
            continue
    return False


def _shown(folder: Path) -> str:
    """A library's folder as a finding names it: the person's home folder as `~`, since it is
    read by an agent and copied into reports. Where it is looked for, and not where a link of
    it leads; that only where the first is not under the home folder."""
    for read in (lambda path: path, Path.resolve):
        try:
            return (Path("~") / read(folder).relative_to(read(Path.home()))).as_posix()
        except (OSError, RuntimeError, ValueError):
            continue
    return folder.as_posix()


def older_copy(root: Path, env: Mapping[str, str] | None = None) -> str | None:
    """A clause saying the installed package is older than the one shipped, or None. A library
    that cannot be looked in is one with no copy: what is installed is not known."""
    try:
        copy = newest(root, env)
    except (OSError, RuntimeError):  # no home folder, a share that does not answer
        return None
    if copy is None or not older(copy.version):
        return None
    return say(
        "the R package {package} installed on this computer is {installed} ({folder}), and this "
        "manuscript-guard was released with {shipped}",
        package=NAME,
        installed=copy.version,
        folder=_shown(copy.folder),
        shipped=shipped(),
    )
