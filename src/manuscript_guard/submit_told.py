"""What `submit` did, for a program to read: `submit --json`.

`submit` builds the paper and puts beside it what a journal asks for. What the build inside it
tells is kept as a build's own is (`build_told`): the stage, how the citations are written, each
Word file copied before it was written over, what was found, and why it stopped. This keeps the
rest: the files of the pack and what each is, what is not in it and why, and what a person has
still to do before it is sent. Each is told where `submit` prints it, and `document` puts them
into the object `submit.schema.json` describes, so the object repeats the command and decides
nothing. The tests hold every `submit` they run to what it printed (tests/held_json.py).
"""

from __future__ import annotations

import contextlib
import json
import os
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from manuscript_guard import build_told
from manuscript_guard.findings import lines_withheld

if TYPE_CHECKING:
    from manuscript_guard.build.submission import Pack

#: The kinds of file a pack holds.
MANUSCRIPT = build_told.MANUSCRIPT
SUPPLEMENT = build_told.SUPPLEMENT
BOX = build_told.BOX
MARKED_UP = build_told.MARKED_UP
LATEX_SOURCE = build_told.LATEX_SOURCE
TITLE_PAGE = "title-page"
CREDIT = "credit-statement"
DECLARATIONS = "declarations"
RESPONSE = "response-letter"
COVERING_LETTER = "covering-letter"
ABSTRACT = "abstract"
RULES = "journal-checklist"
ALT_TEXT = "alternative-text"
COAUTHORS = "coauthor-verification"
REPORTING = "reporting"
FIGURE = "figure"
MANIFEST = "manifest"
KINDS = (MANUSCRIPT, SUPPLEMENT, BOX, MARKED_UP, LATEX_SOURCE, TITLE_PAGE, CREDIT, DECLARATIONS,
         RESPONSE, COVERING_LETTER, ABSTRACT, RULES, ALT_TEXT, COAUTHORS, REPORTING, FIGURE,
         MANIFEST)  # fmt: skip

#: Those a pack may be made without, with the reason said.
NOT_PACKED = (ABSTRACT, RESPONSE, COVERING_LETTER, MARKED_UP, COAUTHORS)

#: What a person does, or is to know, before the pack is sent.
UNCHECKED = "unchecked"
MAIN_DOCUMENT = "main-document"
APPROVAL = "approval"
COAUTHOR_ANSWER = "coauthor-answer"
EARLIER_OUTPUT = "earlier-output"
BEFORE = (UNCHECKED, build_told.REFRESH, build_told.OPEN_REPOSITORY, MAIN_DOCUMENT, RESPONSE,
          build_told.MARKED_UP_NOTE, COAUTHORS, APPROVAL, COAUTHOR_ANSWER, COVERING_LETTER,
          EARLIER_OUTPUT)  # fmt: skip

#: Why no pack was made: a build's reasons, those a build only says its document is not to be
#: sent for, and the pack's own.
DOCUMENT = "document"
MISSING = "missing"
PACK = "pack"
ERRORS = (*(code for code in build_told.ERRORS if code != build_told.NOT_MARKED_UP),
          build_told.HIDES_TEXT, build_told.NAMES_AUTHOR, build_told.UNDEFINED,
          DOCUMENT, MISSING, PACK)  # fmt: skip

#: The steps `submit` says under `serve`, in order (`auditing.progress`). `supplement` only where
#: there is one, `marked-up` only at a revision; and neither for a LaTeX pack, which LaTeX makes
#: in one run and which holds no marked-up copy.
STEPS = ("check", "write", "supplement", "marked-up", "look-over", "pack")

TO_SEE_IT = build_told.Instead("Use --skip-checks only to see what the pack would contain.",
                               {"skip_checks": True})  # fmt: skip
#: Said where a run took the earlier pack away and made none in its place.
EMPTIED = "The pack of an earlier run was taken away before this stopped. Whatever is in"
#: What the outputs to declare are said with, one at a time.
DECLARE = ("Declare in the covering letter, as an earlier output this paper overlaps with "
           "(ICMJE): ")  # fmt: skip


@dataclass(frozen=True)
class Note:
    """A line `submit` prints of one thing: why it is not in the pack, or what is to be known of
    it before the pack is sent."""

    about: str
    says: str
    not_packed: bool = False


@dataclass
class Told:
    """One `submit`, as it tells what it does."""

    build: build_told.Told
    #: Where the pack goes, once the project is read.
    folder: Path | None = None
    pack: Pack | None = None
    #: Whether the pack an earlier run left in that folder was taken away, for this one's.
    emptied: bool = False
    not_packed: dict[tuple[str, str], None] = field(default_factory=dict)
    before: dict[tuple[str, str], None] = field(default_factory=dict)
    #: The exit status, once it has ended.
    status: int | None = None


_NOW: ContextVar[Told | None] = ContextVar("the submit being recorded", default=None)


@contextlib.contextmanager
def recording() -> Iterator[Told]:
    """The `submit` that runs inside is recorded, and the build it makes."""
    with build_told.recording() as build:
        told = Told(build)
        token = _NOW.set(told)
        try:
            yield told
        finally:
            _NOW.reset(token)


def into(folder: Path) -> None:
    """The folder the pack is to be made in."""
    if (told := _NOW.get()) is not None:
        told.folder = folder


def emptying() -> None:
    """The pack of an earlier run is being taken away: from here on there is none, or a part."""
    if (told := _NOW.get()) is not None:
        told.emptied = True


def emptied() -> bool:
    """Whether one was, in the `submit` that runs, and none has been made in its place since."""
    told = _NOW.get()
    return told is not None and told.emptied and told.pack is None


def packed(pack: Pack) -> None:
    """The pack was made. What the checks found of the one on disk, before this took its place, is
    no longer so: that it was of an earlier version, or in a format the journal does not take,
    which the pack's own note says where it holds of this one."""
    from manuscript_guard.gates import main_document
    from manuscript_guard.gates.pack import CODE as STALE

    if (told := _NOW.get()) is not None:
        told.pack = pack
        report = told.build.report
        told.build.report = replace(report, findings=tuple(
            one for one in report.findings
            if one.code not in (STALE, main_document.CODE)))  # fmt: skip


def noted(note: Note) -> None:
    """A line of what is not in the pack, or of what is to be known of it, printed and told."""
    print(f"  {note.says}")
    if note.not_packed:
        if (told := _NOW.get()) is not None:
            told.not_packed[note.about, note.says] = None
    else:
        before_sending(note.about, note.says)


def before_sending(code: str, says: str) -> None:
    """What is still to be done before the pack is sent."""
    if (told := _NOW.get()) is not None:
        told.before[code, says.strip()] = None


def _files(pack: Pack) -> list[dict[str, str]]:
    listed = [*zip(pack.files, pack.kinds, strict=True), (pack.manifest, MANIFEST)]
    return [{"name": path.relative_to(pack.directory).as_posix(), "path": os.path.abspath(path),
             "kind": kind} for path, kind in listed]  # fmt: skip


def _earlier(told: Told) -> str | None:
    """The pack of an earlier run, still there where this one made none. A folder without its
    manifest, which is written last, is no pack."""
    if told.pack is not None or told.folder is None:
        return None
    return os.path.abspath(told.folder) if (told.folder / "MANIFEST.yaml").is_file() else None


def document(told: Told) -> dict[str, Any]:
    """The `submit` as `submit --json` says it."""
    inside = build_told.document(told.build)
    # The build's own come first: they are said as it is made.
    before = {**told.build.before, **told.before}
    return {
        "ok": told.status == 0,
        **{name: inside[name] for name in ("stage", "mode", "mode_why")},
        "pack": None if told.pack is None else {
            "folder": os.path.abspath(told.pack.directory),
            "checked": told.build.checked,
            "files": _files(told.pack),
        },
        "earlier_pack": _earlier(told),
        "emptied": told.emptied and told.pack is None,
        "not_packed": [{"kind": kind, "says": lines_withheld(says)}
                       for kind, says in told.not_packed],
        "before_sending": [{"code": code, "says": lines_withheld(says)} for code, says in before],
        **{name: inside[name] for name in ("kept", "error", "counts", "findings")},
    }  # fmt: skip


def as_json(told: Told) -> str:
    """What `submit --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(document(told), indent=2, ensure_ascii=True)
