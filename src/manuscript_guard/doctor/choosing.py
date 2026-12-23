"""What a person picks of what `doctor` would do, and their yes to it, where the desktop app
asks them.

At a terminal `--install` shows what it will do and asks for a typed yes. An app has no terminal,
and a command it runs through `serve` has nobody at its prompt, so there the yes is tied to the
plan (Basile, 2026-12-20). The app ticks what `doctor --json` offers (`choices`) and asks doctor
again with `--only` for the plan of just that, with its `fingerprint`. It shows that plan, and on
the person's yes gives the fingerprint to `doctor --install --only ... --agreed`. doctor makes
the plan anew and goes on only where it is still the one they saw.

In a command `serve` runs, manuscript-guard itself is never offered, nor an update of the pypdf
beside it: the app brings its own engine, and updates it as a whole (Basile, 2026-12-17).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable

from manuscript_guard.doctor.install import actions
from manuscript_guard.doctor.old_pypdf import PYPDF
from manuscript_guard.doctor.pieces import BY_KEY
from manuscript_guard.doctor.planning import Plan, Project, plan
from manuscript_guard.doctor.probe import MISSING, Machine, Seen
from manuscript_guard.doctor.versions import OWN, PLUGIN, Version, label

INSTALL, UPDATE = "install", "update"


def keys(job: bool) -> tuple[str, ...]:
    """What `--only` takes: each piece, the plugin, and manuscript-guard itself but in a
    command `serve` runs (`job`)."""
    return (*BY_KEY, PLUGIN) if job else (*BY_KEY, OWN, PLUGIN)


def offered(latest: dict[str, Version], job: bool) -> dict[str, Version]:
    """The versions doctor may update: all it asked about, but in a command `serve` runs not
    manuscript-guard's own, nor the pypdf in the engine's Python."""
    return {key: version for key, version in latest.items()
            if key in keys(job) and not (job and key == PYPDF)}  # fmt: skip


def fingerprint(made: Plan) -> str | None:
    """16 hexadecimal digits that stand for all that `--install` would run or fetch for
    `made`, and for nothing else of it; None where that is nothing. Two plans with one
    fingerprint do the same."""
    if made.empty:
        return None
    does = [made.system, made.commands, made.updates, made.r_code, made.better_bibtex]
    return hashlib.sha256(json.dumps(does).encode("utf-8")).hexdigest()[:16]


def choices(seen: dict[str, Seen], project: Project, machine: Machine,
            latest: dict[str, Version], among: Iterable[str]) -> list[dict]:  # fmt: skip
    """Each of `among` that doctor can install or update here, picked alone: what it would do
    for it, and whether the plan with nothing picked has it (`in_plan`)."""
    whole = plan(seen, project, machine.system, machine.which, latest)
    taken = {*whole.installs, *whole.updated}
    taken |= {"r-packages"} if whole.r_code else set()
    taken |= {"better-bibtex"} if whole.better_bibtex else set()
    found = []
    for key in among:
        alone = plan(seen, project, machine.system, machine.which, latest, only=(key,))
        if alone.empty:
            continue
        new = key in alone.installs or (key in seen and seen[key].state == MISSING)
        found.append({"key": key, "name": BY_KEY[key].name if key in BY_KEY else label(key),
                      "does": INSTALL if new else UPDATE, "in_plan": key in taken,
                      "actions": actions(alone)})  # fmt: skip
    return found


__all__ = ["INSTALL", "UPDATE", "choices", "fingerprint", "keys", "offered"]
