"""The text of each stored source PDF, kept between runs of `check` (athlete-leakage-study A9).

G7 has `pdftotext` read each stored PDF on every run, about a second a file: a project with 36
of them spent 32 s of its session start there, and the hooks give the gates 45 s
(`hooks.CHECK_LIMIT`). What a reader gives depends on the file's bytes, on whether it is
asked for the page's layout or for the reading order, and on the reader. So this keeps it in
`build/.cache/texts/`, one file for each PDF and each way of reading it, named by the SHA-256
of the PDF's bytes, with the reader that gave it: the `pdftotext` on PATH by its path, size
and time, or the version of pypdf where there is none. A file whose bytes differ, or a reader
that differs, is read again.

As with `digest_cache` (Basile, 2026-12-11): only a run that may answer from what was kept
does so, which is `check` before submission, `next` and the line the hooks print. Everything a
paper is sent on reads its sources again. A text pypdf gave after `pdftotext` failed is not
kept, so that the next run asks `pdftotext` again. One that does not read, or that another
release wrote, is as none. Each is written as it is read, since a hook is stopped at its
limit, and a run that ends takes away the texts it did not ask for.
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import os
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard import __version__

#: Raised with a change to what `literature.sources._read_pdf` gives for the same file.
SCHEMA = "manuscript-guard/source-texts/1"
#: Under the project's build folder, beside the digests `digest_cache` keeps.
PLACE = Path(".cache") / "texts"
#: The texts' own names, the only ones a run takes away besides what a stopped one left.
_NAME = re.compile(r"[0-9a-f]{64}\.(?:layout|order)\.json")
_PART = ".part"

#: What a source's text is read with: the file, and whether the page's layout is kept. It
#: gives the text and whether the first reader there is gave it.
Extract = Callable[[Path, bool], tuple[str, bool]]


def _reader() -> str:
    """The reader a PDF's text comes from: the `pdftotext` every reading of a PDF uses
    (`pdf_program`), else pypdf."""
    from manuscript_guard import pdf_program

    found = pdf_program.program()
    if found:
        try:
            stat = os.stat(found)
        except OSError:
            return f"pdftotext {os.path.normcase(found)}"
        where = os.path.normcase(os.path.realpath(found))
        return f"pdftotext {where} {stat.st_size} {stat.st_mtime_ns}"
    from importlib import metadata

    try:
        return f"pypdf {metadata.version('pypdf')}"
    except metadata.PackageNotFoundError:
        return "none"


@dataclass
class TextCache:
    """The texts kept in `folder`, read by `reader`, and the names of those this run used.
    `reader` is asked for when a text is first looked up: naming the pdftotext chooses it,
    which runs each where there are several, and most runs read no PDF."""

    folder: Path
    reader_of: Callable[[], str]
    used: set[str] = field(default_factory=set)
    _reader: str | None = field(default=None, init=False, repr=False)

    @property
    def reader(self) -> str:
        if self._reader is None:
            self._reader = self.reader_of()
        return self._reader

    def _file(self, digest: str, layout: bool) -> Path:
        name = f"{digest}.{'layout' if layout else 'order'}.json"
        self.used.add(name)
        return self.folder / name

    def known(self, digest: str, layout: bool) -> str | None:
        """The text kept for these bytes read this way by this reader, or None."""
        try:
            kept = json.loads(self._file(digest, layout).read_text(encoding="utf-8"))
        except (OSError, ValueError, RecursionError):
            return None
        if not isinstance(kept, dict) or not isinstance(kept.get("text"), str):
            return None
        if (kept.get("schema"), kept.get("version"), kept.get("reader")) != (
            SCHEMA, __version__, self.reader
        ):
            return None
        return kept["text"]

    def keep(self, digest: str, layout: bool, text: str) -> None:
        """Keep a text, written whole and then put in place. A folder that cannot be written
        to keeps none: the next run reads the PDF again."""
        file = self._file(digest, layout)
        partial = file.with_name(f"{file.name}.{os.getpid()}{_PART}")
        kept = {"schema": SCHEMA, "version": __version__, "reader": self.reader, "text": text}
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            partial.write_text(json.dumps(kept), encoding="utf-8", newline="\n")
            os.replace(partial, file)
        except OSError:
            pass
        finally:
            with contextlib.suppress(OSError):
                partial.unlink()

    def save(self) -> None:
        """Take away the texts this run did not ask for, and what a stopped run left half
        written; nothing else in the folder."""
        try:
            names = os.listdir(self.folder)
        except OSError:
            return
        for name in names:
            if name not in self.used and (_NAME.fullmatch(name) or name.endswith(_PART)):
                with contextlib.suppress(OSError):
                    (self.folder / name).unlink()


#: The texts kept for the run being made, None outside a run that may answer from them.
_KEPT: contextvars.ContextVar[TextCache | None] = (
    contextvars.ContextVar("manuscript_guard_source_texts", default=None))  # fmt: skip


@contextlib.contextmanager
def texts_kept(build: Path) -> Iterator[None]:
    """Let the run in this block answer from the texts kept under the project's build folder,
    and keep there those it reads. A block inside another is part of it."""
    if _KEPT.get() is not None:
        yield
        return
    kept = TextCache(build / PLACE, _reader)
    token = _KEPT.set(kept)
    try:
        yield
        kept.save()
    finally:
        _KEPT.reset(token)


def read(path: Path, layout: bool, extract: Extract) -> str:
    """The text of the PDF at `path`, as `extract` reads it: kept from an earlier run where
    the run may answer from one, and kept for the next where the first reader gave it and the
    file did not change while it was read."""
    kept = _KEPT.get()
    if kept is None:
        return extract(path, layout)[0]
    try:
        before = path.stat()
        from manuscript_guard.digests import sha256_of

        digest = sha256_of(path)
    except OSError:
        return extract(path, layout)[0]
    text = kept.known(digest, layout)
    if text is not None:
        return text
    text, first = extract(path, layout)
    with contextlib.suppress(OSError):
        after = path.stat()
        if first and (after.st_size, after.st_mtime_ns) == (before.st_size, before.st_mtime_ns):
            kept.keep(digest, layout, text)
    return text
