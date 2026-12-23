"""A copy of manuscript-guard that conda or pixi installed: how it is told from pip's
(`environment`), its latest version on conda-forge (`conda_forge_latest`), and the command
that updates it (`update_command`).

Basile chose on 2026-12-17 that doctor never runs pip inside a conda environment: pip would
put PyPI's files over conda's, and conda's own record of the package, in `conda-meta/`, would
go on naming the old version. So conda updates a conda environment's copy, and pixi a pixi
global one's. A pixi workspace's copy stays at the workspace's lock, as an renv project's R
packages do. A copy pip put in a conda environment keeps pip's line, which the daily update
leaves for the person's yes. Each is held to conda-forge's latest version, not PyPI's, since
conda-forge has a release only some time after PyPI does. Nothing here runs a program.
"""

from __future__ import annotations

import json
import os
import re
from collections.abc import Mapping
from pathlib import Path

from manuscript_guard.doctor.pieces import WINDOWS

#: How manuscript-guard was installed (`versions.Own.kind`), where its environment is conda's
#: or pixi's.
CONDA = "conda"
PIXI_GLOBAL = "pixi global"
PIXI_PROJECT = "pixi workspace"
#: pip's copy in a conda environment, which conda keeps no record of.
CONDA_PIP = "pip in conda"
#: The kinds held to conda-forge's latest version, and updated by conda or pixi.
FROM_CONDA_FORGE = (CONDA, PIXI_GLOBAL)

OWN = "manuscript-guard"
CHANNEL = "conda-forge"
#: conda-forge's record of the package at anaconda.org, whose `latest_version` is the one
#: conda and pixi install.
CONDA_FORGE_RECORD = "https://api.anaconda.org/package/conda-forge/manuscript-guard"
#: The one command that installs a copy of manuscript-guard from conda-forge, with the pandoc
#: and poppler its recipe names.
PIXI_INSTALL = ("pixi", "global", "install", OWN)
#: pixi's own file in each environment it makes (`conda-meta/pixi`), and the name of the
#: manifest pixi global keeps, which that file names for one of its environments.
PIXI_FILE = "pixi"
GLOBAL_MANIFEST = "pixi-global.toml"


def pixi_home(environ: Mapping[str, str], home: Path) -> Path:
    """Where pixi keeps its global environments and its own program: `PIXI_HOME`, else
    `~/.pixi`."""
    return Path(environ["PIXI_HOME"]) if environ.get("PIXI_HOME") else home / ".pixi"


def environment(prefix: Path, installer: str, environ: Mapping[str, str],
                home: Path, package: str = OWN) -> tuple[str, str]:
    """How conda or pixi keeps `package` in the environment at `prefix`, and a pixi workspace's
    manifest; ("", "") where it is neither's, with no `conda-meta/` in it.

    An environment whose pixi file names a manifest other than pixi global's is a workspace's,
    wherever it is: one at `~/pixi.toml` keeps its environments in `~/.pixi/envs` (round 1 of
    the review of #1145). Otherwise the copy is conda's or pixi's only where conda's record of
    the package is in `conda-meta/`, or INSTALLER says `conda`, as conda-forge's build writes
    it, and pip's where neither is, in pixi global's environment too, which pixi updates
    without it. Of the copies conda or pixi installed, pixi global's is one in
    `pixi_home()/envs`, or one whose pixi file names pixi global's manifest; another with a
    pixi file is a workspace's."""
    meta = prefix / "conda-meta"
    if not meta.is_dir():
        return "", ""
    marker = _pixi_file(meta)
    manifest = str(marker.get("manifest_path") or "") if marker else ""
    global_manifest = Path(manifest).name == GLOBAL_MANIFEST
    if manifest and not global_manifest:
        return PIXI_PROJECT, manifest
    if installer != "conda" and not _recorded(meta, package):
        return CONDA_PIP, ""
    if global_manifest or _same(prefix.parent, pixi_home(environ, home) / "envs"):
        return PIXI_GLOBAL, ""
    if marker is not None:
        return PIXI_PROJECT, manifest
    return CONDA, ""


def _pixi_file(meta: Path) -> dict | None:
    """pixi's own file in `meta`; None where there is none, {} where it cannot be read."""
    path = meta / PIXI_FILE
    if not path.is_file():
        return None
    try:
        read = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return read if isinstance(read, dict) else {}


def _recorded(meta: Path, package: str) -> bool:
    """Whether conda's record of `package` is in `meta`, not one of a package whose name only
    starts with it. It is named `<name>-<version>-<build>.json`."""
    record = re.compile(re.escape(package) + r"-\d[^-]*-[^-]+\.json")
    try:
        return any(record.fullmatch(path.name) for path in meta.glob(f"{package}-*.json"))
    except OSError:
        return False


def _same(one: Path, other: Path) -> bool:
    """Whether `one` is the folder `other`, letter case aside on Windows."""
    try:
        mine, theirs = one.resolve(), other.resolve()
    except (OSError, ValueError, RuntimeError):
        return False
    return os.path.normcase(str(mine)) == os.path.normcase(str(theirs))


def conda_forge_latest(machine) -> str | None:
    """The latest version conda-forge's record names; None where the machine asks nothing,
    no answer comes, or the record names none, as before conda-forge has the package."""
    if machine.get is None:
        return None
    answer = machine.get(CONDA_FORGE_RECORD)
    if answer is None or getattr(answer, "status", None) != 200:
        return None
    try:
        latest = json.loads(answer.body).get("latest_version")
    except (ValueError, AttributeError, TypeError):
        return None
    return latest if isinstance(latest, str) and latest else None


def update_command(machine, mine, package: str = OWN) -> tuple[str, ...]:
    """The command that updates `mine`, a copy of `package` whose kind is in `FROM_CONDA_FORGE`:
    conda in its own environment, whichever is active, or pixi global by its environment's
    name."""
    if mine.kind == CONDA:
        return (_conda(machine), "update", "--prefix", mine.prefix, "-c", CHANNEL, package)
    return (_pixi(machine), "global", "update", Path(mine.prefix).name)


def _conda(machine) -> str:
    """The conda that activated the environment (`CONDA_EXE`), else the one on PATH, run as
    found: on Windows the one on PATH is `conda.bat`, which a process is started with by its
    full name alone. Where neither is found, conda's name, for a terminal that has it."""
    named = machine.env.get("CONDA_EXE", "")
    if named and machine.exists(Path(named)):
        return named
    return machine.which("conda") or "conda"


def _pixi(machine) -> str:
    """pixi by its name where it is on PATH; else where its installer puts it."""
    if machine.which("pixi"):
        return "pixi"
    beside = pixi_home(machine.env, machine.home) / "bin" / (
        "pixi.exe" if machine.system == WINDOWS else "pixi")
    return str(beside) if machine.exists(beside) else "pixi"
