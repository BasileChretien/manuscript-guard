"""Whether the pypdf installed is older than 7.2.0, and what updates it (`version`).

pypdf before 7.2.0 has a high-severity flaw: a PDF made to do so makes it use up the computer's
memory (GHSA-vxwm-8m4v-3m2w). pypdf is optional, and opens a PDF source only where `pdftotext`
is missing, so nothing else would tell a person that their copy is old. It is a warning: no
reading of a PDF is refused, and PyPI is not asked for a newer version.

The copy is read from its metadata, without importing it. It is updated by what installed it,
as manuscript-guard's own copy is (`versions.own`), and only after the person's yes: the daily
update runs no command for it and says so. The daily update of manuscript-guard itself may bring
it, where uv or pixi renews the whole environment both are in, as it did before this was here.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from manuscript_guard.doctor.conda import (
    FROM_CONDA_FORGE,
    PIXI_PROJECT,
    environment,
    update_command,
)
from manuscript_guard.doctor.probe import FOUND, Machine, Seen
from manuscript_guard.doctor.versions import (
    CURRENT,
    OUTDATED,
    PIP,
    UNCHECKED,
    UV_PIP,
    Own,
    Version,
    _home,
    numbers,
)

PYPDF = "pypdf"
#: The first version without the flaw, as it is said; a version is compared by its numbers.
MENDED = "7.2.0"


def installed() -> Own:
    """The pypdf this Python has: its version, "" where its metadata does not give one, and what
    installed it."""
    from importlib import metadata

    version, installer = "", ""
    try:
        found = metadata.distribution(PYPDF)
        version = str(found.version or "")
        installer = (found.read_text("INSTALLER") or "").strip()
    except (metadata.PackageNotFoundError, KeyError, ValueError, OSError):
        pass  # What was read before it stands: a version with no installer is pip's.
    prefix = Path(sys.prefix)
    kind, manifest = environment(prefix, installer, os.environ, _home(prefix), PYPDF)
    return Own(version, kind or (UV_PIP if installer == "uv" else PIP), sys.executable,
               prefix=str(prefix), manifest=manifest)  # fmt: skip


def _before(have: tuple[int, ...], mended: tuple[int, ...]) -> bool:
    """Whether `have` comes before `mended`, 7.2 being 7.2.0."""
    longest = max(len(have), len(mended))
    return have + (0,) * (longest - len(have)) < mended + (0,) * (longest - len(mended))


def version(machine: Machine, seen: dict[str, Seen]) -> Version | None:
    """The pypdf found here, held to `MENDED`; None where there is none, or where the machine
    says nothing of it."""
    if machine.pypdf is None or PYPDF not in seen or seen[PYPDF].state != FOUND:
        return None
    copy = machine.pypdf()
    have = numbers(copy.version)
    if have is None:
        what = f"its version, {copy.version}, cannot be compared" if copy.version else (
            "its version cannot be read")  # fmt: skip
        return Version(PYPDF, UNCHECKED, f"{what}, so whether it is older than {MENDED}, which "
                       "mends a flaw, is not known", copy.version or None)  # fmt: skip
    if not _before(have, numbers(MENDED)):
        return Version(PYPDF, CURRENT, f"{copy.version}, not older than {MENDED}; PyPI was not "
                       "asked for a newer one", copy.version)  # fmt: skip
    said = (f"{copy.version} installed; before {MENDED}, a PDF made to do so can make pypdf use "
            "up the computer's memory")  # fmt: skip
    if copy.kind == PIXI_PROJECT:
        # Left at the workspace's lock, as manuscript-guard's own copy there is.
        where = f"the pixi workspace of {copy.manifest}" if copy.manifest else "a pixi workspace"
        return Version(PYPDF, OUTDATED, f"{said}. It stays at the lock of {where}, and `pixi "
                       "update pypdf`, run there, updates it", copy.version)  # fmt: skip
    return Version(PYPDF, OUTDATED, said, copy.version, commands=(_command(machine, copy),),
                   attended=True)  # fmt: skip


def _command(machine: Machine, copy: Own) -> tuple[str, ...]:
    if copy.kind in FROM_CONDA_FORGE:
        return update_command(machine, copy, PYPDF)
    if copy.kind == UV_PIP:
        return ("uv", "pip", "install", "--python", copy.python, "--upgrade", PYPDF)
    # pip's own copy, in a conda environment too (`CONDA_PIP`), and in pipx's, which has pip.
    return (copy.python, "-m", "pip", "install", "--upgrade", PYPDF)
