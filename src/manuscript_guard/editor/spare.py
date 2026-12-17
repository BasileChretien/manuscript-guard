"""A spare check run: a child that imports the whole tool, then waits to be told to check.

Of each check the language server runs, about half is the new process importing the tool
(design page of the language server, "A warm spare"). So the server keeps one spare per open
project: started with `python -m manuscript_guard.editor.spare <root>`, it imports every
module of the package, says `ready` on standard error, and waits for one line on standard
input. Told `check`, it enters the project's folder and runs `check --json` as `python -m
manuscript_guard check --json <root>` would, and it never runs another. Its input closed
instead, because the server ended or let it go, it ends having run nothing.

It holds nothing a check keeps: nothing ran before the word, and Zotero's library and the
pdftotext chosen are read at their first use, after it. It waits in the folder it was started
in, not the project's, so that a project's folder can be moved while the editor is open. Where
the tool was installed again since it started, it runs nothing and ends with `STALE`, and the
server checks in a new process.
"""

from __future__ import annotations

import contextlib
import importlib
import os
import pkgutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO

#: The line that tells a spare to check.
WORD = b"check\n"
#: What a spare says on standard error once it has imported the tool.
READY = "ready"
#: How a spare ends when the tool it imported was installed again since: it ran nothing.
STALE = 75


def stamp_of(path: Path) -> tuple[int, int]:
    """When the file was last written and how long it is: an installer writes every file of
    the package again, and the package's `__init__.py` holds its version."""
    found = path.stat()
    return found.st_mtime_ns, found.st_size


def warm() -> None:
    """Import every module of the package, `__main__` aside, and every name a module puts off
    (`_lazy`), as their first use would."""
    import manuscript_guard

    def unread(_name: str) -> None:  # a package that cannot be imported: its modules are not
        return None

    for found in pkgutil.walk_packages(manuscript_guard.__path__, "manuscript_guard.",
                                       onerror=unread):  # fmt: skip
        if found.name.rsplit(".", 1)[-1] == "__main__":
            continue
        # A module that cannot be imported is the check's to meet again, and to say.
        with contextlib.suppress(Exception):
            importlib.import_module(found.name)
    from manuscript_guard import _lazy

    _lazy.load_all()


def _no_input() -> None:
    """The check's standard input is the null device, as a new process's is: a program it
    starts that read its input would otherwise wait on the server's pipe."""
    quiet = os.open(os.devnull, os.O_RDONLY)
    try:
        os.dup2(quiet, 0)
    finally:
        os.close(quiet)


def serve(root: str, word: BinaryIO, *, package: Path, stamp: tuple[int, int],
          run: Callable[[], int] | None = None) -> int:  # fmt: skip
    """Say `READY`, wait for `WORD`, and run the check of `root`; the exit code is the check's.

    `package` is the package's `__init__.py` as this process imported it, and `stamp` what it
    was then; `run` stands for `cli.main` in a test."""
    print(READY, file=sys.stderr, flush=True)
    if word.readline() != WORD:
        return 0
    _no_input()
    try:
        now = stamp_of(package)
    except OSError:  # the package was put somewhere else, and this copy removed
        now = None
    if now != stamp:
        print(f"manuscript-guard: installed again since this check's process started ({package}); "
              "the check runs in a new process", file=sys.stderr)  # fmt: skip
        return STALE
    try:
        os.chdir(root)
    except OSError as exc:
        print(f"manuscript-guard: the project's folder could not be entered: {exc}",
              file=sys.stderr)  # fmt: skip
        return 2
    # What `python -m manuscript_guard check --json <root>` gives the command line.
    sys.argv = [str(package.with_name("__main__.py")), "check", "--json", root]
    if run is None:
        from manuscript_guard.cli import main as run
    return run()


def main(argv: list[str] | None = None) -> int:
    root = (sys.argv[1:] if argv is None else argv)[0]
    import manuscript_guard

    package = Path(manuscript_guard.__file__)
    stamp = stamp_of(package)  # before the imports, so that none of them is newer than it
    warm()
    return serve(root, sys.stdin.buffer, package=package, stamp=stamp)


if __name__ == "__main__":
    sys.exit(main())
