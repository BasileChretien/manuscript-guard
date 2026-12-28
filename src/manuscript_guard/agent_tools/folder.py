"""The one folder an agent's tools read and write, and where each of them writes in it.

The first guard of `tools`: a file an agent names is inside the paper's folder once its links
are followed, or the call is refused (`Folder.inside`), and so is a tool that would write
somewhere else (`Folder.keeps`).
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.checking.register import REGISTER
from manuscript_guard.contracts import ContractError, load_project
from manuscript_guard.contracts.literature import LEDGER_FILE
from manuscript_guard.contracts.project import find_root
from manuscript_guard.literature.copies import FOLDER, RECORD
from manuscript_guard.literature.passages import PASSAGES_FILE


class Outside(ValueError):
    """A path that is not in the paper's folder."""


@dataclass(frozen=True)
class Place:
    """Where a tool writes: `at`, in one of the project's folders by its name under `paths` of
    `paper.yaml`, or in the paper's own where `of` is empty. With `whole`, whatever stands below
    it is the engine's to write over or take away. Otherwise `at` alone is: a file put in the
    place of another takes the place of a link too, and the one it led to stays as it was."""

    of: str
    at: str = ""
    whole: bool = False


#: The last check, the digests of large inputs and the texts of the stored PDFs, which `check`
#: and `next` keep and clear (`last_check`, `digest_cache`, `text_cache`).
CACHE = (Place("build", ".cache", whole=True),)
#: The document with what it is made from, and the co-authors' checking pages with their register.
DOCUMENT = (Place("build", whole=True), Place("", os.path.dirname(REGISTER)), Place("", REGISTER))
#: The cited works' copies, and their record.
SOURCES = (Place("literature", FOLDER), Place("literature", RECORD))
#: What is recorded of them: a value with its quotation, or a passage.
VALUES = (Place("literature", LEDGER_FILE),)
PASSAGES = (Place("literature", PASSAGES_FILE),)


@dataclass(frozen=True)
class Folder:
    """The paper's folder, the only one the tools read and write."""

    root: Path

    def holds_its_paper(self) -> None:
        """`Outside` where the folder is part of a paper above it: each command looks for
        `paper.yaml` upwards, and would read and build that one. A folder of no paper is one to
        audit a paper in."""
        try:
            found = find_root(self.root)
        except ContractError:
            return
        if found != self.root.resolve():
            raise Outside(f"{self.root} is part of the paper in {found}: name that folder")

    def keeps(self, written: tuple[Place, ...]) -> None:
        """`Outside` where a place a tool writes in stands elsewhere, or links there, by itself
        or by way of what stands below it."""
        if not written:
            return
        try:
            project, _ = load_project(self.root)
        except ContractError:
            return  # No paper to write in, or one the command itself says it cannot read.
        root = Path(os.path.realpath(self.root))
        for place in written:
            waiting = [(project.path(place.of) if place.of else project.root) / place.at]
            seen: set[Path] = set()
            while waiting:
                one = waiting.pop()
                real = Path(os.path.realpath(one))
                if not real.is_relative_to(root):
                    raise Outside(f"{one} leads to {real}: the tools write in the paper's "
                                  "folder alone")  # fmt: skip
                # A link that stays in the folder is followed, once: what is written by way of
                # it is written there.
                if place.whole and real not in seen and real.is_dir():
                    seen.add(real)
                    waiting.extend(_held(one))

    def inside(self, given: str) -> str:
        """`given` as a path from the folder, or `Outside` where it, or what it links to,
        stands elsewhere."""
        root = self.root.resolve()
        found = (root / given).resolve()
        if not found.is_relative_to(root):
            raise Outside(f"{given} is not in the paper's folder, {root}: the tools take files "
                          "of that folder alone")  # fmt: skip
        return found.relative_to(root).as_posix()


def _held(folder: Path) -> list[Path]:
    """What stands in `folder`, or `Outside` where that cannot be told."""
    try:
        return sorted(folder.iterdir())
    except OSError as said:
        raise Outside(f"{folder} cannot be read ({said.strerror or said}), so whether the tools "
                      "would write in the paper's folder alone is not known") from None  # fmt: skip
