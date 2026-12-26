"""`verify --package PKG`: the analysis run again from the package alone.

`verify` copies the whole project, so it cannot see what the package leaves out: a helper in
`lib/` that a script imports is in the copy, every value is reproduced, and the package
deposited beside it stops on its first line. Here the package `package` or `deposit` wrote,
the .zip or the folder, is opened as `audit --package` opens one, held to its own manifest,
and copied to a folder outside any project; what `verify` runs is run there, and compared
with the results packaged.

A script that declared an input the package withholds is not run, and is said not to have
been, with the input and why it is withheld: nothing is wrong with it, and it cannot run. Its
results stay in the copy for a script that reads them, since they are in the package.

It runs the authors' code, so it is `verify`'s and never `check`'s, and it proves no more than
`verify` does (`verify.py`). What it cannot take away is what the computer has besides the
package: a module of the project installed there, a file a script names by an absolute path.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from manuscript_guard.contracts import ContractError, find_root, load_project
from manuscript_guard.contracts.project import Project
from manuscript_guard.other_computers import other_computer
from manuscript_guard.verify import VerifyError, VerifyReport, _values_of, verify

SCHEMA = "manuscript-guard/package-run/1"
#: What the last run of a project's package found, in its build folder: for the release.
RECORD = "package-run.json"
#: The findings of `audit --package` that say the package is not the one its manifest lists.
NOT_AS_WRITTEN = frozenset({"package-manifest-invalid", "package-file-missing",
                            "package-file-changed"})  # fmt: skip


@dataclass(frozen=True)
class WithheldInput:
    """An input a script declared that the package does not hold, why, and who reads it."""

    path: str
    why: str
    read_by: tuple[str, ...]


@dataclass(frozen=True)
class PackageRun:
    given: Path
    name: str
    result: VerifyReport
    withheld: tuple[WithheldInput, ...]
    #: The files the run was of, by their digests, as `files_digest` has them.
    files_sha256: str
    #: Every value the results packaged hold, run again or not.
    values: int

    @property
    def reproduced(self) -> int:
        return sum(len(one.agreed) for one in self.result.comparisons)


def files_digest(files: Mapping[str, str]) -> str:
    """The files of a package a run is of, by path and digest: each but those the package
    writes of itself, so that a package and the release made of it are the same files."""
    from manuscript_guard.deposit.plan import WRITTEN

    lines = [f"{sha}  {path}\n" for path, sha in sorted(files.items()) if path not in WRITTEN]
    return hashlib.sha256("".join(lines).encode("utf-8")).hexdigest()


def owner(given: Path) -> Project | None:
    """The project whose build folder the package is in, or None where it is in none."""
    try:
        root = find_root(given.resolve().parent)
        project, _ = load_project(root)
        build = project.path("build").resolve()
    except (ContractError, OSError):
        return None
    return project if given.resolve().is_relative_to(build) else None


def _environment(project: Project | None) -> dict[str, str]:
    """The environment a script runs in: this one, without the folders of the project itself
    that PYTHONPATH adds to every import, since a reader has none of them."""
    env = dict(os.environ)
    if project is None or not env.get("PYTHONPATH"):
        return env
    root = project.root.resolve()
    kept = [entry for entry in env["PYTHONPATH"].split(os.pathsep)
            if not (os.path.isabs(entry) and Path(entry).resolve().is_relative_to(root))]
    env["PYTHONPATH"] = os.pathsep.join(kept)
    return env


def _provenance(fragment: Path) -> dict:
    from manuscript_guard.deposit.counts import read_fragment

    found = read_fragment(fragment).get("provenance")
    return found if isinstance(found, dict) else {}


def withheld_inputs(project: Project, withheld: Mapping[str, str]) -> list[WithheldInput]:
    """The inputs the results of a package say they were read from, that its manifest lists
    as withheld and that are not in it, each with the scripts that read it."""
    from manuscript_guard.deposit.plan import canonical

    why = {os.path.normcase(canonical(path)): said for path, said in withheld.items()}
    found: dict[str, tuple[str, str, set[str]]] = {}
    folder = project.path("results")
    for fragment in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        provenance = _provenance(fragment)
        for record in provenance.get("inputs") or []:
            path = canonical(record["path"]) if isinstance(record, dict) and record.get("path") \
                else ""  # fmt: skip
            key = os.path.normcase(path)
            if path and key in why and (other_computer(path, project.root)
                                        or not (project.root / path).is_file()):  # fmt: skip
                held = found.setdefault(key, (path, why[key], set()))
                held[2].add(str(provenance.get("generated_by") or ""))
    return [WithheldInput(path, said, tuple(sorted(scripts)))
            for path, said, scripts in sorted(found.values())]  # fmt: skip


def _not_run(project: Project, away: list[WithheldInput]) -> dict[str, str]:
    """The fragments whose scripts need an input that is withheld, each with what it needs: a
    script that wrote several is run for none of them."""
    out = {}
    folder = project.path("results")
    for fragment in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        script = str(_provenance(fragment).get("generated_by") or "")
        needs = [one for one in away if script and script in one.read_by]
        if needs:
            out[fragment.name] = f"{script} was not run: it reads " + ", ".join(
                f"{one.path} ({one.why})" for one in needs) + ", which the package withholds"
    return out


def verify_package(given: Path, *, only: list[str] | None = None, rscript: str | None = None,
                   python: str | None = None, timeout: int | None = None
                   ) -> PackageRun:  # fmt: skip
    """The package at `given`, a .zip or a folder, run again from a copy of it alone."""
    from manuscript_guard.auditing.package import check
    from manuscript_guard.auditing.unpack import Refused, opened

    if not given.exists():
        raise VerifyError(f"{given} does not exist")
    try:
        with opened(given) as root:
            read = check(given, root)
            wrong = [item.message for item in read.found if item.code in NOT_AS_WRITTEN]
            if wrong:
                raise VerifyError("the package is not as its own records list it, so it was not "
                                  "run: " + "; ".join(wrong[:5]))  # fmt: skip
            try:
                project, report = load_project(root)
            except ContractError as exc:
                raise VerifyError(f"{given.name}: {exc}") from None
            if project.root.resolve() != root.resolve() or not report.ok:
                said = "; ".join(f.message for f in report.failures[:3]) or "no paper.yaml"
                raise VerifyError(f"{given.name} holds no project file verify can read: {said}")
            away = withheld_inputs(project, read.withheld)
            result = verify(project, only=only, rscript=rscript, python=python, package=given,
                            timeout=timeout,
                            not_run=_not_run(project, away),
                            env=_environment(owner(given)))  # fmt: skip
            return PackageRun(given, root.name, result, tuple(away),
                              files_digest(read.digests), _values(project))  # fmt: skip
    except Refused as exc:
        raise VerifyError(str(exc)) from None


def _values(project: Project) -> int:
    from manuscript_guard.deposit.counts import read_fragment

    return sum(len(_values_of(read_fragment(fragment)))
               for fragment in sorted(project.path("results").glob("*.json")))  # fmt: skip


def record_run(project: Project, run: PackageRun) -> Path:
    """Write what the run found into the project's build folder, for a release to say."""
    path = project.path("build") / RECORD
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "schema": SCHEMA,
        "ran_on": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "package": run.name,
        "files_sha256": run.files_sha256,
        "values": run.values,
        "reproduced": run.reproduced,
        "not_run": [{"fragment": name, "why": why} for name, why in run.result.skipped],
        "failed": sorted(one.fragment for one in run.result.comparisons if not one.ok),
        "ok": bool(run.result.ok),
    }
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    return path


def recorded_run(project: Project) -> dict | None:
    """What `record_run` wrote last, or None where there is none that can be read."""
    try:
        record = json.loads((project.path("build") / RECORD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) and record.get("schema") == SCHEMA else None


def withheld_lines(run: PackageRun) -> list[str]:
    """The inputs the package withholds, as the command prints them."""
    if not run.withheld:
        return []
    return ["Inputs the package withholds, and the scripts not run for want of them:",
            *(f"  {one.path} ({one.why}): {', '.join(one.read_by)}" for one in run.withheld)]


__all__ = ["RECORD", "SCHEMA", "PackageRun", "WithheldInput", "files_digest", "owner",
           "record_run", "recorded_run", "verify_package", "withheld_inputs",
           "withheld_lines"]  # fmt: skip
