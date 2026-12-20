"""What `doctor` prints: `text` for a person, `as_json` for an agent (schema
manuscript-guard/doctor/1, `contracts/schemas/doctor.schema.json`).

Plain words for each state, no symbols, so that a console that cannot print them (Windows'
in some languages) prints the report all the same.
"""

from __future__ import annotations

import json

from manuscript_guard import __version__
from manuscript_guard.doctor.pieces import (
    BY_KEY,
    CONDITIONS,
    LINUX,
    MACOS,
    OPTIONAL,
    PIECES,
    WINDOWS,
)
from manuscript_guard.doctor.planning import IF, NEEDED, NOT_NEEDED, Plan, Project, alone, need
from manuscript_guard.doctor.probe import FOUND, MISSING, PARTIAL, UNSEEN, Seen
from manuscript_guard.doctor.versions import CURRENT, OUTDATED, OWN, PLUGIN, UNCHECKED, label

SCHEMA = "manuscript-guard/doctor/1"
SYSTEMS = {WINDOWS: "Windows", MACOS: "macOS", LINUX: "Linux"}
WORDS = {FOUND: "found", MISSING: "MISSING", PARTIAL: "PARTLY", UNSEEN: "unseen"}
#: A version's state, in the column the pieces' states are in.
VERSION_WORDS = {CURRENT: "current", OUTDATED: "OLDER", UNCHECKED: "unknown"}
HEADINGS = (
    (NEEDED, "Needed"),
    (IF, "Needed only by some projects"),
    (OPTIONAL, "Optional"),
)


def lacking(seen: dict[str, Seen], project: Project) -> list[str]:
    """The pieces needed here that are missing or only partly there."""
    return [piece.key for piece in PIECES if need(piece, project) == NEEDED
            and seen[piece.key].state in (MISSING, PARTIAL)]  # fmt: skip


def _where(project: Project) -> str:
    if project.root is None:
        return "outside a project, so each piece a project may need is listed"
    uses = [project.format or "markdown"]
    uses += [f"{language} analysis" for language in project.languages]
    return f"for the project at {project.root} ({', '.join(uses)})"


def _piece_lines(piece, seen: Seen, status: str, system: str, version=None) -> list[str]:
    lines = [f"  {WORDS[seen.state]:<8} {piece.name}: {seen.said}"]
    if version is not None and version.state == OUTDATED:
        lines.append(f"           out of date: {version.said}")
    if seen.state != FOUND:
        lines.append(f"           unlocks: {piece.unlocks}")
        if status != NEEDED:
            if piece.when != OPTIONAL:
                lines.append(f"           needed for {CONDITIONS[piece.when]}")
            if seen.state == MISSING or (seen.state == PARTIAL and not seen.fix):
                lines.append(f"           to add it: {_to_add(piece, seen, system)}")
        else:
            lines.append(f"           without it: {piece.without}")
    if seen.fix:
        lines.append(f"           to put it right: {seen.fix}")
    return lines


def _to_add(piece, seen: Seen, system: str) -> str:
    """How to add a piece the project does not need, alone."""
    if piece.key == "r-packages":
        from manuscript_guard.setup.tools import R_PACKAGES, r_advice

        return f"in R, {r_advice(seen.lacks or R_PACKAGES)}"
    return alone(piece, system) or "; ".join(piece.by_hand_on(system)) or piece.page


def text(seen: dict[str, Seen], project: Project, plan: Plan, versions: dict | None = None) -> str:
    """The report for a person: each piece by whether it is needed here, manuscript-guard
    itself, then the plan."""
    versions = versions or {}
    system = plan.system
    out = [f"manuscript-guard doctor: this {SYSTEMS[system]} machine, {_where(project)}", ""]
    for status, heading in HEADINGS:
        pieces = [piece for piece in PIECES if need(piece, project) == status]
        if not pieces:
            continue
        out.append(heading)
        for piece in pieces:
            out += _piece_lines(piece, seen[piece.key], status, system, versions.get(piece.key))
        out.append("")
    skipped = [piece.name for piece in PIECES if need(piece, project) == NOT_NEEDED]
    if skipped:
        out += [f"Not needed by this project: {', '.join(skipped)}.", ""]
    out += _own_lines(versions)
    out += _unasked_lines(versions)
    out += _plan_lines(plan, seen, project)
    return "\n".join(out).rstrip() + "\n"


def _own_lines(versions: dict) -> list[str]:
    mine = [versions[key] for key in (OWN, PLUGIN) if key in versions]
    if not mine:
        return []
    out = ["manuscript-guard itself"]
    out += [f"  {VERSION_WORDS[version.state]:<8} {label(version.key)}: {version.said}"
            for version in mine]  # fmt: skip
    return [*out, ""]


def _unasked_lines(versions: dict) -> list[str]:
    """The programs whose latest version was not learned, a line for each reason."""
    reasons: dict[str, list[str]] = {}
    for version in versions.values():
        if version.state == UNCHECKED and version.key not in (OWN, PLUGIN):
            reasons.setdefault(version.said, []).append(label(version.key))
    if not reasons:
        return []
    return [*(f"Not checked for a newer version: {', '.join(names)} ({said})."
              for said, names in reasons.items()), ""]


def _plan_lines(plan: Plan, seen: dict[str, Seen], project: Project) -> list[str]:
    missing = lacking(seen, project)
    out = []
    # The Connector cannot be seen, so its step is there every time: the rest can still be.
    if not missing and not plan.fixes and all(key == "connector" for key, _ in plan.by_hand):
        out += ["Everything needed here that doctor can see is installed.", ""]
    if plan.commands:
        out += ["To install what is missing, run:", f"  {plan.line}", ""]
    elif plan.no_manager and missing:
        out += [f"No package manager was found: {plan.no_manager}.", ""]
    if plan.conda_forge:
        out += ["Or, with pixi (https://pixi.sh), install a copy of manuscript-guard of its own "
                "from conda-forge, which brings pandoc and poppler with it:",
                f"  {' '.join(plan.conda_forge)}", ""]
    if plan.updates:
        which = "these, a line each" if len(plan.updates) > 1 else "this"
        out += [f"To update what is out of date, run {which}:",
                *(f"  {line}" for line in plan.update_lines)]
        if plan.for_powershell:
            out.append("(A line that starts with & is written for PowerShell, the terminal "
                       "Windows opens; in cmd or Git Bash, leave out that & and the space "
                       "after it.)")
        out.append("")
    if plan.r_code:
        out += ["Then, in R:", f"  {plan.r_code}", ""]
    if plan.by_hand:
        out.append("By hand, a step each:")
        for key in dict.fromkeys(key for key, _said in plan.by_hand):
            steps = [said for named, said in plan.by_hand if named == key]
            out.append(f"  - {BY_KEY[key].name}:" if len(steps) > 1
                       else f"  - {BY_KEY[key].name}: {steps[0]}")  # fmt: skip
            out += [f"      {said}" for said in steps] if len(steps) > 1 else []
        out.append("")
    if plan.fixes:
        out.append("To use what is there already:")
        out += [f"  - {command}" for _key, command in plan.fixes]
        out.append("")
    if not plan.empty:
        picked = "".join(f" --only {key}" for key in plan.only)
        out.append(f"Or run `manuscript-guard doctor --install{picked}`, which shows what it "
                   "will do, asks you to type yes, then does it.")
    while out and not out[-1]:
        out.pop()
    return out


def as_json(seen: dict[str, Seen], project: Project, plan: Plan,
            versions: dict | None = None, daily: str | None = None,
            choices: list[dict] | None = None, fingerprint: str | None = None) -> str:
    """The same as `text`, for an agent or an app, with what the last daily update did
    (`daily`), what a person can pick (`choosing.choices`) and what stands for the plan in
    their yes (`choosing.fingerprint`)."""
    pieces = [{
        "key": piece.key, "name": piece.name, "need": need(piece, project), "when": piece.when,
        "state": seen[piece.key].state, "said": seen[piece.key].said,
        "unlocks": piece.unlocks, "without": piece.without, "page": piece.page,
        "fix": seen[piece.key].fix,
    } for piece in PIECES]
    data = {
        "schema": SCHEMA,
        "tool_version": __version__,
        "system": plan.system,
        "project": None if project.root is None else {
            "root": str(project.root), "format": project.format,
            "languages": list(project.languages), "repository": project.repository,
        },
        "pieces": pieces,
        "lacking": lacking(seen, project),
        "plan": {
            "manager": plan.manager,
            "commands": [list(argv) for argv in plan.commands],
            "line": plan.line,
            "installs": list(plan.installs),
            "r_code": plan.r_code,
            "better_bibtex": plan.better_bibtex,
            "by_hand": [{"key": key, "said": said} for key, said in plan.by_hand],
            "fixes": [{"key": key, "command": command} for key, command in plan.fixes],
            "no_manager": plan.no_manager,
            "updates": [list(argv) for argv in plan.updates],
            "update_lines": list(plan.update_lines),
            "updated": list(plan.updated),
            "conda_forge": " ".join(plan.conda_forge) or None,
            "only": list(plan.only),
            "choices": choices or [],
            "fingerprint": fingerprint,
        },
        "versions": [{
            "key": version.key, "state": version.state, "said": version.said,
            "installed": version.installed, "latest": version.latest, "admin": version.admin,
        } for version in (versions or {}).values()],
        "daily_update": daily,
    }
    return json.dumps(data, indent=2, ensure_ascii=False)
