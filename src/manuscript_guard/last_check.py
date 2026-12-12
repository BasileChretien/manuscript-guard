"""Where the project stood at the last check that finished, for the hooks (athlete A9).

The session start and the end of a turn wait `hooks.CHECK_LIMIT` for the gates, and a project
whose check takes longer was told only that the check did not finish. `check` and the hooks'
own line, when they finish, keep here the stage, how many findings failed and warned, and when,
in `build/.cache/last-check.json`; a hook that runs out of time gives that, with its time, after
saying that where the project stands now is not known (Basile, 2026-12-11). `next` writes
nothing, and nothing is kept in CI. Nothing reads it but the hooks: it is what a check said,
not a check.
"""

from __future__ import annotations

import contextlib
import json
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = "manuscript-guard/last-check/1"
#: Under the project's build folder, beside the caches of `digest_cache` and `text_cache`.
PLACE = Path(".cache") / "last-check.json"


@dataclass(frozen=True)
class LastCheck:
    stage: str
    failing: int
    warnings: int
    #: When the check finished, in UTC.
    finished: datetime


def record(project, stage: str, report) -> None:
    """Keep what this run found, outside CI. A folder that cannot be written to keeps
    nothing."""
    from manuscript_guard.digest_cache import in_ci

    if in_ci():
        return
    file = project.path("build") / PLACE
    kept = {
        "schema": SCHEMA,
        "stage": stage,
        "failing": len(report.failures),
        "warnings": len(report.warnings),
        "finished": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    partial = file.with_name(f"{file.stem}.{os.getpid()}.part")
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        partial.write_text(json.dumps(kept) + "\n", encoding="utf-8", newline="\n")
        os.replace(partial, file)
    except OSError:
        pass
    finally:
        with contextlib.suppress(OSError):
            partial.unlink()


def _count(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _build(root: Path) -> Path:
    """The project's build folder, where paper.yaml puts it; `build` where it cannot be read."""
    from manuscript_guard.contracts import ContractError, load_project

    try:
        project, _report = load_project(root)
        return project.path("build")
    except (ContractError, ValueError, OSError, TypeError):
        return root / "build"


def read(root: Path) -> LastCheck | None:
    """The last check of the project at `root` that finished, or None where none is kept in a
    form this release reads."""
    from manuscript_guard.policy import DESCRIPTIONS

    try:
        kept = json.loads((_build(root) / PLACE).read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(kept, dict) or kept.get("schema") != SCHEMA:
        return None
    stage, finished = kept.get("stage"), kept.get("finished")
    if not isinstance(stage, str) or stage not in DESCRIPTIONS or not isinstance(finished, str):
        return None
    if not (_count(kept.get("failing")) and _count(kept.get("warnings"))):
        return None
    try:
        when = datetime.fromisoformat(finished)
    except ValueError:
        return None
    if when.tzinfo is None:
        return None
    return LastCheck(stage, kept["failing"], kept["warnings"], when.astimezone(timezone.utc))
