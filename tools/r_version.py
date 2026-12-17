"""Keep the R package's version, and the day of a release: `python tools/r_version.py`, and
`... raise` at a release.

The R package `r/manuscriptguard` has a version of its own, the release in which it last
changed, so that a copy installed before a change can be told from one installed after it.
`src/manuscript_guard/data/r_package.json` holds the version, a digest of the package as it was
released with it, and, where it has changed since, a digest of the package as it stands.

Two people run this:

- **A pull request that changes `r/manuscriptguard`** runs it with nothing after it, which
  records the package as changed and waiting for a release. It picks no number.
- **The maintainer, raising the toolkit's version**, runs it with `raise` once the four version
  lines are written. Where the package has changed since its number, the number becomes the
  release's, in DESCRIPTION, in the emitter and in the record; where it has not, nothing of it
  moves. Either way the release and its day, in UTC, go into `data/release.json`, which
  `manuscript-guard cite` gives the day from (Basile, 2026-11-30).

`tests/test_r_package.py` fails on a package whose code is neither the one recorded as released
nor the one recorded as waiting, and, where it can see the commit a change is made on, on a
release that leaves a change waiting or records no day of its own.

The VS Code extension, `editors/vscode`, has a version of its own in the same way (Basile,
2026-12-16), recorded in `data/vscode_extension.json`: a pull request that changes it runs this
tool too, and the release's `raise` gives it its number in `package.json` and
`package-lock.json`. `tests/test_vscode_extension.py` holds it as the R package is held.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PACKAGE = REPO / "r" / "manuscriptguard"
RECORD = REPO / "src" / "manuscript_guard" / "data" / "r_package.json"
RELEASE = REPO / "src" / "manuscript_guard" / "data" / "release.json"
DESCRIPTION = PACKAGE / "DESCRIPTION"
EMIT = PACKAGE / "R" / "emit.R"

#: Where the number is written in the package, each with what stands before and after it.
PLACES = {
    DESCRIPTION: re.compile(r"(?m)^(Version: )(\S+)()$"),
    EMIT: re.compile(r'(?m)^(mg_package_version <- ")([^"\n]+)(")$'),
}
TOOLKIT = re.compile(r'(?m)^__version__ = "([^"]+)"$')


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8").replace("\r\n", "\n")


def written() -> dict[str, str]:
    """The version each place of the package gives, by file."""
    found = {}
    for path, pattern in PLACES.items():
        (one,) = pattern.finditer(_text(path))
        found[path.relative_to(REPO).as_posix()] = one.group(2)
    return found


#: What a package is made of: its files at the top, its code, and what it installs and documents.
TOP = ("DESCRIPTION", "LICENSE", "NAMESPACE")
FOLDERS = {"R": ("*.R", "*.r"), "inst": ("*",), "man": ("*.Rd",), "data": ("*",), "src": ("*.*",)}


def _files() -> list[Path]:
    found = [PACKAGE / name for name in TOP if (PACKAGE / name).is_file()]
    for folder, patterns in FOLDERS.items():
        found += {path for pattern in patterns for path in (PACKAGE / folder).rglob(pattern)
                  if path.is_file() and not path.name.startswith(".")
                  and path.suffix not in (".o", ".so", ".dll")}  # fmt: skip
    return sorted(found, key=lambda one: one.relative_to(PACKAGE).as_posix())


def digest() -> str:
    """The package's digest: the name and the content of each file it is made of, line endings
    and its own version left out. What else is in the folder, a plot R left there, is no part
    of it."""
    whole = hashlib.sha256()
    for path in _files():
        data = path.read_bytes().replace(b"\r\n", b"\n")
        if path in PLACES:
            data = PLACES[path].sub(r"\1\3", data.decode("utf-8")).encode("utf-8")
        name = path.relative_to(PACKAGE).as_posix()
        whole.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return whole.hexdigest()


def record() -> dict:
    return json.loads(RECORD.read_text(encoding="utf-8"))


def toolkit() -> str:
    (one,) = TOOLKIT.finditer(_text(REPO / "src" / "manuscript_guard" / "__init__.py"))
    return one.group(1)


def _write(held: dict) -> None:
    RECORD.write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8", newline="\n")


def note() -> str:
    """Record the package as it stands: waiting for a release, where it is not the released."""
    held, now = record(), digest()
    waiting = None if now == held["sha256"] else now
    if held.get("waiting") == waiting:
        return f"{RECORD.name} is as it should be"
    held.pop("waiting", None)
    if waiting is not None:
        held["waiting"] = waiting
    _write(held)
    if waiting:
        return "r/manuscriptguard is recorded as changed; the next release raises its version"
    return f"r/manuscriptguard is what {held['version']} was released with"


class NotARelease(Exception):
    """The toolkit's number is not a new one: nothing is raised to it."""


def _numbers(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def base() -> str:
    """The commit a change is made on: the one named, as for the comparison of old with new, or
    where this branch left `origin/main`."""
    named = os.environ.get("MANUSCRIPT_GUARD_BASE")
    return named or (_git("merge-base", "HEAD", "origin/main") or "").strip()


def _git(*args: str) -> str | None:
    done = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True,
                          encoding="utf-8", timeout=60)  # fmt: skip
    return done.stdout if done.returncode == 0 else None


def at_base(path: str) -> str | None:
    """A file as the commit a change is made on has it; None where that cannot be read."""
    commit = base()
    return _git("show", f"{commit}:{path}") if commit else None


def merging() -> bool:
    """Whether a merge is under way and not committed: the branch is still where it was before
    it, and what `main` raised reads as this branch's (round 4 of #884). A squash of `main` reads
    so too, committed or not: a branch takes `main` by merging it."""
    return bool((_git("rev-parse", "--quiet", "--verify", "MERGE_HEAD") or "").strip())


def toolkit_at_base() -> str | None:
    text = at_base("src/manuscript_guard/__init__.py")
    found = TOOLKIT.search(text.replace("\r\n", "\n")) if text is not None else None
    return found.group(1) if found else None


def today() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _release_in(text: str) -> dict:
    try:
        held = json.loads(text)
    except ValueError:
        return {}
    return held if isinstance(held, dict) else {}


def release_record() -> dict:
    """The last release whose day was recorded, or nothing where none was."""
    try:
        return _release_in(RELEASE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def release_at_base() -> dict:
    return _release_in(at_base(RELEASE.relative_to(REPO).as_posix()) or "")


def record_release(release: str) -> str:
    """Record the day of this release, once: run again, it keeps the day it has. A day the base
    has for it was left by a branch that released nothing, and is no day of this release (round 4
    of #893)."""
    held = release_record()
    if held.get("version") == release and held != release_at_base():
        return f"{RELEASE.name} has {release} already"
    held = {"schema": "manuscript-guard/release/1", "version": release, "released": today()}
    RELEASE.write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8", newline="\n")
    return f"{RELEASE.name} gives {release} the day {held['released']}"


def raised_here(held: dict, release: str) -> bool:
    """Whether this branch has raised the package already, to another number than its release
    now has: the lines were written again, because another release took the first."""
    at = at_base(RECORD.relative_to(REPO).as_posix())
    before = json.loads(at)["version"] if at is not None else held["version"]
    return held["version"] not in (before, release)


def raise_version() -> str:
    """Record the day of this release, and give the package its number where it has changed
    since its own."""
    if merging():
        raise NotARelease("a merge is under way: commit it, and run this again")
    held, now, release = record(), digest(), toolkit()
    # The release before this one, and not the package's own number, which is often several
    # releases back: a raise run first would stamp a release that is out, without the change.
    before = toolkit_at_base()
    if before is None:
        raise NotARelease("the commit this branch left origin/main at is not here to compare "
                          "with: run `git fetch origin`, with its history in a shallow clone")
    if _numbers(release) <= _numbers(before):
        raise NotARelease(f"the toolkit is at {release}, and this branch left origin/main at "
                          f"{before}: write the four version lines first")  # fmt: skip
    day = record_release(release)
    if now == held["sha256"] and not raised_here(held, release):
        note()
        return (f"r/manuscriptguard has not changed since {held['version']}: its version stays; "
                f"{day}")  # fmt: skip
    for path, pattern in PLACES.items():
        text = pattern.sub(lambda found: found.group(1) + release + found.group(3), _text(path))
        path.write_text(text, encoding="utf-8", newline="\n")
    _write({"schema": held["schema"], "version": release, "sha256": now})
    return f"r/manuscriptguard is now {release}, in DESCRIPTION, emit.R and {RECORD.name}; {day}"


# ----------------------------------------------------------------------- the VS Code extension

#: The root package's name and version, as `package.json` has them once and `package-lock.json`
#: twice: at its top and as the package `""`. No dependency has the extension's name.
NAMED = re.compile(r'(?m)^( +"name": "manuscript-guard",\n +"version": ")([^"\n]+)(")')
#: Where the extension's number is written, and how many times in each file.
EXTENSION_PLACES = {"package.json": 1, "package-lock.json": 2}
#: What the extension is made of: its files at the top, and its code. Not what npm installs or
#: the compiler writes.
EXTENSION_TOP = ("package.json", "package-lock.json", "tsconfig.json", "README.md", "LICENSE",
                 "icon.png", ".vscodeignore")  # fmt: skip
EXTENSION_SCHEMA = "manuscript-guard/vscode-extension/1"


def extension() -> Path:
    """The extension's folder, read from REPO when asked, as the tests move REPO."""
    return REPO / "editors" / "vscode"


def extension_record_path() -> Path:
    return REPO / "src" / "manuscript_guard" / "data" / "vscode_extension.json"


def extension_written() -> dict[str, list[str]]:
    """The versions each place of the extension gives, by file."""
    found = {}
    for name, times in EXTENSION_PLACES.items():
        numbers = [one.group(2) for one in NAMED.finditer(_text(extension() / name))]
        if len(numbers) != times:
            raise ValueError(f"{name} gives the extension's version {len(numbers)} times, not "
                             f"{times}")  # fmt: skip
        found[name] = numbers
    return found


def _extension_files() -> list[Path]:
    folder = extension()
    found = [folder / name for name in EXTENSION_TOP if (folder / name).is_file()]
    found += [path for path in (folder / "src").rglob("*.ts") if path.is_file()]
    return sorted(found, key=lambda one: one.relative_to(folder).as_posix())


def extension_digest() -> str:
    """The extension's digest, as the package's: line endings and its own version left out."""
    whole = hashlib.sha256()
    for path in _extension_files():
        name = path.relative_to(extension()).as_posix()
        data = path.read_bytes().replace(b"\r\n", b"\n")
        if name in EXTENSION_PLACES:
            data = NAMED.sub(r"\1\3", data.decode("utf-8")).encode("utf-8")
        whole.update(name.encode() + b"\0" + hashlib.sha256(data).digest())
    return whole.hexdigest()


def extension_record() -> dict:
    return json.loads(extension_record_path().read_text(encoding="utf-8"))


def _write_extension(held: dict) -> None:
    extension_record_path().write_text(json.dumps(held, indent=2) + "\n", encoding="utf-8",
                                       newline="\n")  # fmt: skip


def note_extension() -> str:
    """Record the extension as it stands: waiting for a release, where it is not the released."""
    if not extension_record_path().is_file():
        return "no VS Code extension here: nothing of it is recorded"
    held, now = extension_record(), extension_digest()
    waiting = None if now == held["sha256"] else now
    if held.get("waiting") == waiting:
        return f"{extension_record_path().name} is as it should be"
    held.pop("waiting", None)
    if waiting is not None:
        held["waiting"] = waiting
    _write_extension(held)
    if waiting:
        return "editors/vscode is recorded as changed; the next release raises its version"
    return f"editors/vscode is what {held['version']} was released with"


def raise_extension(release: str) -> str:
    """Give the extension the release's number where it has changed since its own. Run after
    `raise_version`, which refuses a release that is not one before anything moves."""
    if not extension_record_path().is_file():
        return "no VS Code extension here: nothing of it moves"
    held, now = extension_record(), extension_digest()
    at = at_base(extension_record_path().relative_to(REPO).as_posix())
    before = json.loads(at)["version"] if at is not None else held["version"]
    if now == held["sha256"] and held["version"] in (before, release):
        note_extension()
        return f"editors/vscode has not changed since {held['version']}: its version stays"
    for name in EXTENSION_PLACES:
        path = extension() / name
        text = NAMED.sub(lambda found: found.group(1) + release + found.group(3), _text(path))
        path.write_text(text, encoding="utf-8", newline="\n")
    _write_extension({"schema": EXTENSION_SCHEMA, "version": release, "sha256": now})
    return (f"editors/vscode is now {release}, in package.json, package-lock.json and "
            f"{extension_record_path().name}")  # fmt: skip


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["raise"]):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        print(raise_version() if arguments else note())
    except NotARelease as exc:
        print(f"nothing is raised: {exc}", file=sys.stderr)
        return 1
    print(raise_extension(toolkit()) if arguments else note_extension())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
