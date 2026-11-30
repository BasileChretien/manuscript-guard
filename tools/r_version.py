"""Keep the R package's version: `python tools/r_version.py`, and `... raise` at a release.

The R package `r/manuscriptguard` has a version of its own, the release in which it last
changed, so that a copy installed before a change can be told from one installed after it.
`src/manuscript_guard/data/r_package.json` holds the version, a digest of the package as it was
released with it, and, where it has changed since, a digest of the package as it stands.

Two people run this:

- **A pull request that changes `r/manuscriptguard`** runs it with nothing after it, which
  records the package as changed and waiting for a release. It picks no number.
- **The maintainer, raising the toolkit's version**, runs it with `raise` once the four version
  lines are written. Where the package has changed since its number, the number becomes the
  release's, in DESCRIPTION, in the emitter and in the record; where it has not, nothing moves.

`tests/test_r_package.py` fails on a package whose code is neither the one recorded as released
nor the one recorded as waiting, and, where it can see the commit a change is made on, on a
release that leaves a change waiting.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PACKAGE = REPO / "r" / "manuscriptguard"
RECORD = REPO / "src" / "manuscript_guard" / "data" / "r_package.json"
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


def digest() -> str:
    """The package's digest: every file's name and content, its line endings and its own
    version left out. Hidden files, and what R writes when it builds, are no part of it."""
    whole = hashlib.sha256()
    for path in sorted(PACKAGE.rglob("*"), key=lambda one: one.relative_to(PACKAGE).as_posix()):
        name = path.relative_to(PACKAGE).as_posix()
        if not path.is_file() or any(part.startswith(".") for part in name.split("/")):
            continue
        if path.suffix in (".o", ".so", ".dll", ".Rhistory"):
            continue
        text = _text(path)
        if path in PLACES:
            text = PLACES[path].sub(r"\1\3", text)
        whole.update(name.encode() + b"\0" + hashlib.sha256(text.encode()).digest())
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


def raise_version() -> str:
    """Give the package this release's number, where it has changed since its own."""
    held, now, release = record(), digest(), toolkit()
    if now == held["sha256"]:
        note()
        return f"r/manuscriptguard has not changed since {held['version']}: its version stays"
    for path, pattern in PLACES.items():
        text = pattern.sub(lambda found: found.group(1) + release + found.group(3), _text(path))
        path.write_text(text, encoding="utf-8", newline="\n")
    _write({"schema": held["schema"], "version": release, "sha256": now})
    return f"r/manuscriptguard is now {release}, in DESCRIPTION, emit.R and {RECORD.name}"


def main(arguments: list[str]) -> int:
    if arguments not in ([], ["raise"]):
        print(__doc__, file=sys.stderr)
        return 2
    print(raise_version() if arguments else note())
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
