"""The digests of large inputs, kept between runs of `check`.

G1 takes the digest of every input an analysis declares, and a study of a pharmacovigilance
database declares several gigabytes of it: `check` then reads them all, on every run, beside
the analyses that are reading them too. Within one run each is read once (`digests.digests_once`).
Between runs, this keeps each one's digests in `build/.cache/digests.json` under its path, with
its size and the time it was last written, and a file whose three are as they were is not read
again (Basile's choice, 2026-11-26, #809).

What rests on it is work in progress: `check` before submission, `next` and the line the hooks
print. Everything a paper is sent on reads its inputs whole: `check` at submission, `build`,
`submit`, `package`, `verify`, and any run in CI. The file is a cache and no record. Deleted,
it is made again; one that does not read, or that another release wrote, is as none.

What a gate reads as an input is kept: one an analysis declares, an output `harvest` took in
and a site's receipt of one, held-out data the plan names, a file of a related paper's snapshot.
Three are not, because reading them again costs little or their size and time do not tell them
apart:

* a file smaller than `SMALLEST`, whose reading costs less than the bookkeeping saves;
* a file written less than `SETTLED` before it was read: rewritten to the same size within one
  tick of the clock that stamps it, it would look unchanged, as git's index has it;
* a file that changed while it was read.

A file rewritten later to the same size, its time set back, is taken for the one that was
read (DESIGN.md, Known gaps).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard import __version__

#: Raised with a change to what `digests._spellings` takes: the version below is the release's,
#: which a copy installed from git keeps across commits (round 1 of #882).
SCHEMA = "manuscript-guard/digests/2"
#: Under the project's build folder, beside what the build keeps there.
PLACE = Path(".cache") / "digests.json"
#: In bytes. A text file of this size is read and hashed in about a hundredth of a second.
SMALLEST = 1 << 20
#: In nanoseconds: the widest tick a file system stamps a file with, FAT's two seconds.
SETTLED = 2_000_000_000
#: In seconds: how often, at most, a run writes what it has read so far.
EVERY = 1.0

_DIGEST = re.compile(r"[0-9a-f]{64}")


def _usable(entry: object) -> bool:
    return (
        isinstance(entry, list)
        and len(entry) == 3
        and all(isinstance(part, int) and not isinstance(part, bool) for part in entry[:2])
        and isinstance(entry[2], list)
        and bool(entry[2])
        and all(isinstance(one, str) and _DIGEST.fullmatch(one) for one in entry[2])
    )


def _read(file: Path) -> dict[str, list]:
    """The entries of the cache at `file`; none where it is not there, does not read, or was
    written by another release, whose digests may be taken another way."""
    try:
        kept = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return {}
    if not isinstance(kept, dict) or kept.get("schema") != SCHEMA:
        return {}
    if kept.get("version") != __version__ or not isinstance(kept.get("files"), dict):
        return {}
    return {path: entry for path, entry in kept["files"].items() if _usable(entry)}


@dataclass
class DigestCache:
    """The digests kept at `file`, read when a run begins, added to as each file is read, and
    left at the end holding those of the files this run asked about, so that one no longer
    declared leaves the cache."""

    file: Path
    before: dict[str, list] = field(default_factory=dict)
    now: dict[str, list] = field(default_factory=dict)
    #: When this run last wrote what it had read so far.
    wrote: float = float("-inf")

    @classmethod
    def at(cls, build: Path) -> DigestCache:
        file = build / PLACE
        return cls(file, _read(file))

    @staticmethod
    def _name(path: Path) -> str:
        # What a link leads to, so that a link moved to another file is another entry; and the
        # suffix it is read by, which says whether its line endings are content: one file under
        # two suffixes has the digests of each (round 1 of #882).
        suffix = path.suffix.lower()
        return f"{suffix}:{os.path.normcase(os.path.realpath(path))}"

    def known(self, path: Path, found: os.stat_result) -> tuple[str, ...] | None:
        """The digests kept for `path`, where it has the size and the time it had then."""
        name = self._name(path)
        entry = self.before.get(name)
        if entry is None or entry[:2] != [found.st_size, found.st_mtime_ns]:
            return None
        self.now[name] = entry
        return tuple(entry[2])

    def keep(self, path: Path, found: os.stat_result, began: int, digests: tuple[str, ...]) -> None:
        """Keep the digests of `path`, as `found` when its reading began, at `began`
        nanoseconds since the epoch; not where it was written just before, or since."""
        try:
            after = path.stat()
        except OSError:
            return
        if (after.st_size, after.st_mtime_ns) != (found.st_size, found.st_mtime_ns):
            return
        if began - found.st_mtime_ns < SETTLED:
            return
        self.now[self._name(path)] = [found.st_size, found.st_mtime_ns, list(digests)]
        # As they are taken, since a hook is stopped at its limit: what it read in that time is
        # kept, and the next run reads the rest. Once a second, so that thousands of files are
        # not thousands of writings; and beside what another run wrote meanwhile.
        if time.monotonic() - self.wrote >= EVERY:
            self._write({**self.before, **_read(self.file), **self.now})
            self.wrote = time.monotonic()

    def save(self) -> None:
        """Keep the files this run asked about and no other, where that is another cache."""
        if self.now != self.before:
            self._write(self.now)

    def _write(self, files: dict[str, list]) -> None:
        """Write the cache, whole and then put in place. A folder that cannot be written to
        keeps none: the next run reads the files again."""
        kept = {"schema": SCHEMA, "version": __version__, "files": files}
        partial = self.file.with_name(f"{self.file.stem}.{os.getpid()}.part")
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            partial.write_text(json.dumps(kept, indent=1, sort_keys=True) + "\n",
                               encoding="utf-8", newline="\n")  # fmt: skip
            os.replace(partial, self.file)
        except OSError:
            pass
        finally:
            # Not there, once it is put in place. Taking away what a stop left can fail for
            # the reason writing did: a read-only disk, a `build` that is a file, a scanner
            # that holds it (round 1 of #882).
            with contextlib.suppress(OSError):
                partial.unlink()


def wanted(*, at_submission: bool) -> bool:
    """Whether a run may answer from the cache: not at submission, nor in CI, where `build/`
    may be restored from another run."""
    return not at_submission and not in_ci()


def in_ci(environ: Mapping[str, str] | None = None) -> bool:
    """Whether this runs in CI, by the variable every runner sets; `environ` is read in place
    of the process's own where it is given."""
    # Whatever a runner sets it to: GitHub's is `true`, Woodpecker's its own name.
    ci = (os.environ if environ is None else environ).get("CI", "").strip().lower()
    return ci not in ("", "0", "false", "no", "off")
