"""A Word file someone changed since it was built is kept before a build writes over it.

A co-author's sentence, a comment, an answer to one: typed in `build/manuscript.docx` and saved,
it was gone at the next build, exit 0, with no word of it. A build now copies such a file to a
name of its own, `manuscript.edited-2026-12-25.docx`, before it writes over it or takes it away,
says so, and goes on (Basile, 2026-12-25). The copy is made first, so that there is no moment
with neither, whatever stops the build.

Whether a file changed is told from its bytes. `written` records the SHA-256 of each Word file
once the build has done with it, in `build/.cache/word-files.json`, and `make_way` compares.
Where nothing is recorded, as of a file an older version built, a copy is made as well and the
build says it cannot tell, but for a file no program has saved since (`_as_the_build_left_it`).
A refresh of the citations by Zotero in Word changes the file like any other edit.

Every build of a document calls these through `document.build_document`. The two commands that
then write in what was built, `review --suggestions` and `references --comments`, call them for
that as well: the author answers in those very files.
"""

from __future__ import annotations

import contextlib
import glob
import itertools
import json
import os
import re
import shutil
import zipfile
from collections.abc import Iterator
from datetime import date
from pathlib import Path

from manuscript_guard import build_told
from manuscript_guard.build.document import BuildError, DocumentHeldOpen, refuse_held_open
from manuscript_guard.digests import sha256_of

#: Where the digests are, in the build folder's `.cache`.
RECORD = "word-files.json"
#: The one kind of file kept: a PDF, or what else `-o` may name, is not edited and sent back.
WORD = ".docx"
_KEPT = re.compile(r".+\.edited-\d{4}-\d{2}-\d{2}(-\d+)?\.docx", re.IGNORECASE)


class NotKept(BuildError):
    """A changed file could not be copied, so nothing is written over it."""


class SavedMeanwhile(DocumentHeldOpen):
    """A file the build had just written was saved by another program before it was finished."""


def is_kept_copy(name: str) -> bool:
    """Whether a file of this name is a copy kept here, which no build makes again and `check`
    has nothing to say of."""
    return _KEPT.fullmatch(name) is not None


# ------------------------------------------------------------------- around each write


def make_way(project, path: Path) -> None:
    """Called before a build writes `path`, once nothing of its own refuses to: the file there
    is kept where someone changed it or may have. `NotKept` where it cannot be."""
    if path.suffix.lower() != WORD:
        return
    if path.is_file():
        _keep(project, path)
    with recorded(project) as record:
        entry = record.get(_key(project, path))
        if entry is not None:
            # Until `written`, what is there may be neither the file it was nor a whole one.
            entry["writing"] = True


def written(project, path: Path) -> str | None:
    """Called after each step that writes in `path`: the file is the build's as it is now, and
    its digest is the answer, for `refuse_saved_since`."""
    if path.suffix.lower() != WORD:
        return None
    # A build that made the document must not fail over its receipt: the next one keeps a copy.
    with contextlib.suppress(OSError):
        digest = sha256_of(path)
        with recorded(project) as record:
            record[_key(project, path)] = {"sha256": digest}
        return digest
    return None


def refuse_saved_since(project, path: Path, digest: str | None) -> None:
    """Raise `SavedMeanwhile` where `path` is no longer what `written` saw. Outside Windows
    nothing holds a document that Word has open, and one saved while the boxes were built was
    stamped as the current paper, with the old text and the edit in it. It is left as it was
    saved, and the next build finds it changed."""
    if digest is not None and sha256_of(path) != digest:
        raise SavedMeanwhile(
            f"{_shown(project, path)} was saved by another program while it was being built, and "
            "is left as it was saved. Close it there and run the command again: a copy of it is "
            "kept first."
        )


def take_away(project, path: Path) -> None:
    """Delete `path`, of which the build makes no new one, and keep it first where someone
    changed it or may have. `DocumentHeldOpen` where it is open in Word, and nothing is done."""
    if not path.is_file():
        return
    if path.suffix.lower() == WORD:
        refuse_held_open(path)
        _keep(project, path)
    path.unlink()
    with recorded(project) as record:
        record.pop(_key(project, path), None)


# ------------------------------------------------------------------------ the copy


def _keep(project, path: Path) -> None:
    digest = sha256_of(path)
    with recorded(project) as record:
        entry = record.get(_key(project, path))
    if entry is not None and entry["sha256"] == digest:
        return
    known = entry is not None and not entry.get("writing")
    if not known and _as_the_build_left_it(path):
        return
    try:
        copy = _copied(path, digest)
    except OSError as exc:
        raise NotKept(
            f"{_shown(project, path)} was changed since it was built, or may have been, and no "
            f"copy of it could be made ({exc}): nothing was written over it. Move it out of the "
            "way and run the command again."
        ) from exc
    importable = _importable(copy)
    force = importable and _text_changed(project, copy)
    build_told.kept(
        path, copy, known=known, importable=importable, force=force,
        says=_says(project, path, copy, known=known, importable=importable, force=force),
    )  # fmt: skip


def _copied(path: Path, digest: str) -> Path:
    """The copy: one already here with the same bytes, which a build that then failed left, or
    a new one under a name no file has."""
    for one in sorted(path.parent.glob(f"{glob.escape(path.stem)}.edited-*")):
        if is_kept_copy(one.name) and one.is_file() and sha256_of(one) == digest:
            return one
    for number in itertools.count(1):
        again = "" if number == 1 else f"-{number}"
        copy = path.with_name(
            f"{path.stem}.edited-{date.today().isoformat()}{again}{path.suffix}")
        try:
            made = copy.open("xb")
        except FileExistsError:
            continue
        try:
            with made, path.open("rb") as held:
                shutil.copyfileobj(held, made)
        except OSError:
            with contextlib.suppress(OSError):
                copy.unlink()
            raise
        with contextlib.suppress(OSError):
            shutil.copystat(path, copy)  # when it was edited, for whoever looks for it
        return copy
    raise AssertionError("unreachable")


def _as_the_build_left_it(path: Path) -> bool:
    """Whether no program has saved `path` since `roundtrip.stamp_into` did, which ends each
    build of the paper and its supplement. It writes its own part last and as a Unix member, and
    leaves pandoc's as pandoc marks them. Word writes every member anew, all alike (Word 16,
    looked at on 2026-12-25), as does any program that writes an archive whole: none leaves one
    member marked unlike the others. False of a document built otherwise, a box's or the
    annotated copy, of which nothing is known."""
    from manuscript_guard.roundtrip import RoundTripError, stamp_of

    try:
        if stamp_of(path) is None:
            return False
        with zipfile.ZipFile(path) as archive:
            *parts, last = archive.infolist()
    except (OSError, zipfile.BadZipFile, RoundTripError):
        return False
    return (last.filename == "docProps/custom.xml"
            and last.create_system == 3 and bool(parts)
            and last.date_time == parts[0].date_time
            and all(part.create_system == 0 for part in parts))


def _importable(copy: Path) -> bool:
    """Whether `import` reads the copy: it says which source it was built from, is no marked-up
    copy, and what `import` asks of it first can be read. A box's file, the annotated copy and a
    file built by none of ours do not say."""
    from manuscript_guard.markedup import marked_up_of
    from manuscript_guard.roundtrip import RoundTripError, stamp_of
    from manuscript_guard.safexml import UnsafeDocument
    from manuscript_guard.tracked import TrackedError

    try:
        if stamp_of(copy) is None or marked_up_of(copy) is not None:
            return False
        _asks(copy)
    except (RoundTripError, TrackedError, UnsafeDocument):
        return False
    return True


def _text_changed(project, copy: Path) -> bool:
    """Whether the sources have changed since the copy's file was built, most often why there is
    a build at all: `import` then refuses the copy unless it is given `--force`."""
    from manuscript_guard.gates.review import document_digest
    from manuscript_guard.roundtrip import stamp_of

    # Said of a copy that is made: what cannot be read now is the build's to say, or `import`'s.
    with contextlib.suppress(Exception):
        return stamp_of(copy) != document_digest(project)
    return False


def _asks(copy: Path) -> tuple[bool, bool]:
    """Whether the copy is of a document that asks to be answered in Word, a panel's suggested
    changes or the reference proposals; and whether a suggested change in it is still open, for
    which `import` refuses it. Raises where the copy cannot be read, as `import` does."""
    from manuscript_guard import tracked

    offered = tracked.offered_of(copy) or []
    still_open = tracked.pending(copy, {one["author"] for one in offered})
    return bool(offered or tracked.currency_offered_of(copy)), still_open > 0


def _says(project, path: Path, copy: Path, *, known: bool, importable: bool,
          force: bool) -> str:  # fmt: skip
    file, kept = _shown(project, path), _shown(project, copy)
    asks, still_open = _asks(copy) if importable else (False, False)
    changes = ("an edit, a decision, or an answer" if asks else
               "an edit, a comment, or a refresh of its citations by Zotero")
    why = (f"{file} had changed since it was built ({changes})" if known else
           f"nothing here says whether {file} changed since it was built")
    named = f'"{kept}"' if " " in kept else kept
    held = "its edits and answers" if asks else "its edits"
    if not importable:
        then = "`import` does not read this one: carry over by hand what was changed in it"
    elif force:
        # An answer that rests on no edit is brought in whatever its paragraph has become.
        brings = ("brings them in, an edit only where its" if asks else "brings in each one whose")
        then = (f"the sources have changed since too, so `manuscript-guard import {named} "
                f"--force` shows {held}, and `--apply` with it {brings} paragraph still reads as "
                "it did")
    else:
        then = (f"`manuscript-guard import {named}` shows {held}, and `--apply` brings them "
                f"into the {'project' if asks else 'sources'}")
    if still_open:
        then = f"accept or reject in Word each suggested change still open in it first; {then}"
    return f"kept {kept}: {why}; {then}"


def _shown(project, path: Path) -> str:
    """From the project's root where it is in the project, as `import` is given it there, and
    whole elsewhere. A link by its own name, which is the one its copy is made beside."""
    try:
        where = path.parent.resolve().relative_to(project.root.resolve())
        return (where / path.name).as_posix()
    except ValueError:
        return os.path.abspath(path)


# ------------------------------------------------------------------------ the record


@contextlib.contextmanager
def recorded(project) -> Iterator[dict[str, dict]]:
    """What is recorded of each Word file, `{path: {"sha256": ..., "writing": true}}`, written
    back where it was changed. One that cannot be read says nothing, and one that cannot be
    written is left as it was: either way the next build keeps a copy too many, not one too
    few."""
    place = project.path("build") / ".cache" / RECORD
    try:
        read = json.loads(place.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        read = {}
    record = {key: dict(entry) for key, entry in read.items()
              if isinstance(entry, dict) and isinstance(entry.get("sha256"), str)
              } if isinstance(read, dict) else {}  # fmt: skip
    was = json.dumps(record, sort_keys=True)
    yield record
    if json.dumps(record, sort_keys=True) == was:
        return
    with contextlib.suppress(OSError):
        place.parent.mkdir(parents=True, exist_ok=True)
        pending = place.with_name(f"{place.name}.{os.getpid()}.tmp")
        pending.write_text(json.dumps(record, indent=1, sort_keys=True), encoding="utf-8")
        os.replace(pending, place)


def _key(project, path: Path) -> str:
    """`path` as the record names it: from the project's root where it is in the project, so
    that the project can be moved, and whole where `-o` put it elsewhere. A link by its own
    name, as `_shown` has it: a build puts a file in its place."""
    found = os.path.normcase(os.path.join(os.path.realpath(path.parent), path.name))
    root = os.path.normcase(os.path.realpath(project.root))
    if found.startswith(root + os.sep):
        found = found[len(root) + 1 :]
    return found.replace("\\", "/")
