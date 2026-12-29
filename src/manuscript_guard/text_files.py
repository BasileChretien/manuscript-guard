"""The files of the paper's text, written only where they are still the ones that were read.

`bind --apply`, `import --apply` and `setup apply` read the text, work out what to write in
it, and write it. In between, an author may save the same file in an editor. `bind` and
`import` take the places of what they replace when they read, and wrote at those places into
the file as it stood at the end: a line saved in between was cut in two. `setup` lost it.

So a command takes the files here before it reads anything of them (`TextFiles.of`), and
writes through what it took (`TextFiles.write`): every file it writes, or none where one of
those it read has changed since. Each is written beside the file and then put in its place,
so that whoever reads it sees the old text or the new one, whole.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import shutil
import stat
import tempfile
import time
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.said import say

#: How many times a file is read, or put in its place, before the command gives up on it, and
#: how long it waits in between, in seconds: Windows replaces no file that is open, and a program
#: that keeps a folder in step, or looks for viruses, opens each for a moment.
_ATTEMPTS = 5
_PAUSE = 0.05
#: The byte-order mark, which is no character of the text a program is given.
_MARK = chr(0xFEFF)


class TextChangedError(ContractError):
    """A file of the text is not the one the command read, so nothing was written."""


class TextNotWrittenError(ContractError):
    """A file of the text could not be written."""


@contextlib.contextmanager
def beside(path: Path, data: bytes) -> Iterator[Path]:
    """A new file in `path`'s folder that holds `data`, with the mode of the file at `path`,
    to be put in its place with `os.replace`. It is gone at the end where it was not. Its
    name begins with a dot, so that no reader of the manuscript's folder takes it for a file
    of the text."""
    handle, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.stem}.", suffix=".tmp")
    made = Path(name)
    try:
        with os.fdopen(handle, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        # `mkstemp` makes the file readable by its owner only: the old file's mode is kept.
        shutil.copymode(path, made)
        yield made
    finally:
        if made.exists():
            with contextlib.suppress(OSError):
                # On Windows a file marked read-only cannot be deleted until it is unmarked.
                os.chmod(made, stat.S_IWRITE | stat.S_IREAD)
            with contextlib.suppress(OSError):
                made.unlink()


def held_bytes(path: Path) -> bytes:
    """What the file holds, read again for a moment while another program holds it: a file that
    cannot be read just then is not one that somebody changed."""
    for _attempt in range(1, _ATTEMPTS):
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise
        except OSError:
            time.sleep(_PAUSE)
    return path.read_bytes()


def _bytes(path: Path) -> bytes | None:
    """What the file holds, or None where there is none or it cannot be read."""
    try:
        return held_bytes(path)
    except OSError:
        return None


@dataclass(frozen=True)
class TextFiles:
    """The files of the text as a command found them: what each held, and None for one that
    could not be read, which the command's own reading then says. `root` is the folder they
    are named from."""

    held: Mapping[Path, bytes | None]
    root: Path

    @classmethod
    def of(cls, project) -> TextFiles:
        """Every file the gates read as the manuscript's text, with the packages and classes
        beside a LaTeX one, which its reader reads too."""
        from manuscript_guard.gates.numbers import source_files
        from manuscript_guard.text.reader import LATEX, reader_for

        reader = reader_for(project)
        paths = reader.files()
        if reader.format == LATEX:
            for glob in ("*.sty", "*.cls"):
                paths += source_files(reader.manuscript_dir, glob=glob)
        return cls.at(paths, project.root)

    @classmethod
    def at(cls, paths: Iterable[Path], root: Path) -> TextFiles:
        """The files at `paths` as they are now."""
        return cls({path: _bytes(path) for path in paths}, root)

    def and_at(self, paths: Iterable[Path]) -> TextFiles:
        """These, and the files at `paths` as they are now, but for one found already, which
        stays as it was."""
        new = {path: _bytes(path) for path in paths if self.held.get(path) is None}
        return replace(self, held={**self.held, **new})

    def writable(self, paths: Iterable[Path]) -> None:
        """Raise `TextNotWrittenError` where one of the files at `paths` is not to be replaced,
        for a command that would refuse before it does anything else."""
        for path in paths:
            self._place(path)

    def unchanged(self) -> None:
        """Raise `TextChangedError` where a file is no longer as it was found."""
        self._compare(self.held)

    def _compare(self, paths: Iterable[Path]) -> None:
        """`unchanged`, of `paths` alone. One that was not found has changed."""
        changed = [self._name(path) for path in dict.fromkeys(paths)
                   if _bytes(path) != self.held.get(path)]  # fmt: skip
        if changed:
            raise TextChangedError(say(
                "{files} changed while the command ran, so nothing was written to the text. "
                "Run it again.", files=changed))  # fmt: skip

    def told(self, texts: Mapping[Path, str]) -> list[dict[str, str | None]]:
        """Each of `texts` for a program to read, as `import --json` and `bind --json` say what
        they change: the file, the digest of what it held when the command found it, and what it
        holds with the change, as `serve`'s `text/read` gives a file's text."""
        said = []
        for path, text in texts.items():
            was = self.held.get(path)
            said.append({
                "file": Path(self._name(path)).as_posix(),
                "digest": None if was is None else hashlib.sha256(was).hexdigest(),
                "text": text.removeprefix(_MARK),
            })  # fmt: skip
        return said

    def write(self, texts: Mapping[Path, bytes]) -> None:
        """Write each of `texts` in its file: all of them, or none where a file that was
        found has changed since or one cannot be written."""
        if not texts:
            return
        self._compare((*self.held, *texts))
        done: list[Path] = []
        path = next(iter(texts))
        try:
            with contextlib.ExitStack() as made:
                ready = {}
                for path in texts:
                    place = self._place(path)
                    ready[path] = place, made.enter_context(beside(place, texts[path]))
                for path, (place, new) in ready.items():
                    self._put(new, place, path)
                    done.append(path)
        except (TextChangedError, OSError) as exc:
            left = [self._name(one) for one in done if not self._put_back(one, texts[one])]
            if isinstance(exc, TextChangedError) and not left:
                raise
            raise TextNotWrittenError(_why(self._name(path), exc, left)) from exc

    def _put(self, new: Path, place: Path, path: Path) -> None:
        """Put `new` in the place of the file at `path`, tried again while another program
        holds it, and never over a file that changed while it did."""
        for attempt in range(1, _ATTEMPTS + 1):
            self._compare([path])
            try:
                os.replace(new, place)
                return
            except OSError:
                if attempt == _ATTEMPTS:
                    raise
                time.sleep(_PAUSE)

    def _put_back(self, path: Path, written: bytes) -> bool:
        """Whether the file at `path`, which this command wrote, is as it was found again.
        One that somebody has saved since is theirs, and stays."""
        was, place = self.held[path], Path(os.path.realpath(path))
        if was is None or _bytes(path) != written:
            return False
        try:
            with beside(place, was) as old:
                os.replace(old, place)
        except OSError:
            return False
        return True

    def _place(self, path: Path) -> Path:
        """The file to put a new one in the place of: the one a link leads to, so that the
        link stays one. Refused where its owner made it read-only, which a POSIX system would
        replace all the same, since a rename asks the folder alone; and where it has a second
        name, which would keep the old text."""
        place = Path(os.path.realpath(path))
        found = place.stat()
        if not os.access(place, os.W_OK):
            raise TextNotWrittenError(say(
                "{file} is read-only, so nothing was written to the text. Make it writable "
                "first if it is to be changed.", file=self._name(path)))  # fmt: skip
        if found.st_nlink > 1:
            raise TextNotWrittenError(say(
                "{file} has a second name on the disk (a hard link), which would keep the old "
                "text, so nothing was written to the text. Make it a file of its own first.",
                file=self._name(path)))  # fmt: skip
        return place

    def _name(self, path: Path) -> str:
        """The file as the reports name it, by its path from `root`."""
        inside = path.is_relative_to(self.root)
        return path.relative_to(self.root).as_posix() if inside else str(path)


def _why(name: str, exc: Exception, left: list[str]) -> str:
    """The sentence of a file that could not be written, and of those written before it that
    could not be put back."""
    changed = isinstance(exc, TextChangedError)
    reason = say("it changed") if changed else getattr(exc, "strerror", None) or str(exc)
    if left:
        return say(
            "{file} could not be written ({reason}), and {written} was written before it and "
            "could not be put back. Look at what changed there before running it again.",
            file=name, reason=reason, written=left)  # fmt: skip
    return say(
        "{file} could not be written ({reason}), so nothing was written to the text. Where "
        "another program holds the file open, close it there, then try again.",
        file=name, reason=reason)  # fmt: skip


__all__ = ["TextChangedError", "TextFiles", "TextNotWrittenError", "beside", "held_bytes"]
