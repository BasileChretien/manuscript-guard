"""What a build did, for a program to read: `build --json`.

A build says what it makes, what it finds and why a document is not to be sent in sentences,
as it goes. Each place that says one tells it here as well, in the same call or beside it, and
`document` puts what was told into the object `build.schema.json` describes. So the object
repeats the build and decides nothing: `sendable` is true only where the build ended with exit
status 0, made the paper, and told no reason against sending it.

What is told goes to the build being recorded (`recording`), which `cli_build.cmd_build` starts.
Where none is, as when `submit` or `checker build` runs the same functions, it goes nowhere. The
tests hold every build they run to the sentences it printed (tests/held_json.py).

Beside the commands and not in the package `build`, which imports what makes a document: the
command line imports this as it starts.
"""

from __future__ import annotations

import contextlib
import json
import os
import sys
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from manuscript_guard.findings import Report, lines_withheld

#: The kinds of file a build makes.
MANUSCRIPT = "manuscript"
SUPPLEMENT = "supplement"
BOX = "box"
ANNOTATED = "annotated"
MARKED_UP = "marked-up"
LATEX_SOURCE = "latex-source"
CODE_LINKS = "code-links"
CHECKER_PAGE = "checker-page"
KINDS = (MANUSCRIPT, SUPPLEMENT, BOX, ANNOTATED, MARKED_UP, LATEX_SOURCE, CODE_LINKS, CHECKER_PAGE)

#: Why a build says its document is not to be sent.
UNCHECKED = "unchecked"
HIDES_TEXT = "hides-text"
NAMES_AUTHOR = "names-author"
UNREADABLE = "unreadable"
NO_SUPPLEMENT = "supplement-not-built"
UNDEFINED = "undefined-reference"
FOR_ITS_AUTHORS = "annotated-copy"
NO_PAPER = "no-paper"
STOPPED = "stopped"
REASONS = (UNCHECKED, HIDES_TEXT, NAMES_AUTHOR, UNREADABLE, NO_SUPPLEMENT, UNDEFINED,
           FOR_ITS_AUTHORS, NO_PAPER, STOPPED)  # fmt: skip

#: What the person does before sending a document the build has nothing against.
REFRESH = "refresh-in-word"
OPEN_REPOSITORY = "repository-public"
MARKED_UP_NOTE = "marked-up-copy"
NAMES_NOT_READ = "names-not-read"
BEFORE = (REFRESH, OPEN_REPOSITORY, MARKED_UP_NOTE, NAMES_NOT_READ)

#: Why a build stopped before it had made what it was asked for.
OPTIONS = "options"
PROJECT = "project"
IN_CONFIDENCE = "in-confidence"
CHECKS = "checks-failing"
NO_PANDOC = "pandoc-missing"
NO_LATEX = "latex-missing"
NO_ZOTERO = "zotero-not-ready"
HELD_OPEN = "held-open"
NOT_WRITTEN = "not-written"
MISREAD = "misread"
NOT_MARKED_UP = "marked-up"
LATEX = "latex"
BUILD = "build"
UNEXPECTED = "unexpected"
ERRORS = (OPTIONS, PROJECT, IN_CONFIDENCE, CHECKS, NO_PANDOC, NO_LATEX, NO_ZOTERO, HELD_OPEN,
          NOT_WRITTEN, MISREAD, NOT_MARKED_UP, LATEX, BUILD, UNEXPECTED)  # fmt: skip

#: The steps a build says under `serve`, in order (`auditing.progress`). `supplement` only where
#: there is one; a PDF's build says the first two, since LaTeX makes its documents in one run, and
#: so does the annotated copy's, which is one document.
STEPS = ("check", "write", "supplement", "look-over")


@dataclass(frozen=True)
class Instead:
    """What would work where the build stopped: a sentence, and the values of `build`'s own
    arguments to give with those it was given."""

    says: str
    values: dict[str, Any]


SKIP_CHECKS = Instead("Use --skip-checks to override.", {"skip_checks": True})
OFFLINE_INSTEAD = Instead("`--offline` formats citations from references.bib instead.",
                          {"offline": True})  # fmt: skip
IF_ZOTERO = Instead("If Zotero is not running, `--offline` formats citations from "
                    "references.bib instead.", {"offline": True})  # fmt: skip
WITH_MARKED_UP = Instead("Give --marked-up as well.", {"marked_up": True})
WITHOUT_LATEX = Instead("Without --latex, the build writes Word documents.", {"latex": False})

#: What a live build's reader sees until Zotero has written each citation. Printed of the paper;
#: told, and not printed, where only the supplement cites a work of Zotero's.
TO_REFRESH = ("Until Zotero refreshes them in Word (its Zotero tab, Refresh), a reader sees "
              "placeholders for these citations and for the reference list. For anyone without "
              "Zotero, build it with --offline.")  # fmt: skip

#: Said after what LaTeX left undefined in a box that is a file of its own, which no build prints.
IN_A_BOX = "undefined in a box that is a file of its own: its PDF prints `?` where it stands"

#: What no build of a PDF prints, and a program that shows `sendable` has to know: a Word
#: document is read for its authors' names where the review is blind, and a PDF is not.
NAMES_UNREAD = ("The journal's review is blind, and the build of a PDF does not look in it for the "
                "authors' names: `manuscript-guard submit` does.")  # fmt: skip

#: Said of a build that ended well where no paper is, which its printed sentences do not notice.
NOWHERE = "No paper is where the build wrote it: it has been moved or deleted since."

#: Why a build asked for live citations and writing LaTeX has none.
IN_A_PDF = "a PDF holds no Zotero fields: LaTeX prints its citations as text"


@dataclass(frozen=True)
class Made:
    path: Path
    kind: str
    checked: bool


@dataclass(frozen=True)
class Kept:
    """A Word file someone changed, or may have, and the copy made of it (`build.kept`)."""

    file: Path
    copy: Path
    #: Whether it did change since it was built, or that cannot be told.
    known: bool
    #: Whether `import` reads the copy, and whether only with `--force`.
    importable: bool
    force: bool
    says: str


@dataclass
class Told:
    """One build, as it tells what it does."""

    stage: str | None = None
    #: Whether the checks passed, which each file made is said with.
    checked: bool = False
    mode: str | None = None
    mode_why: str | None = None
    made: list[Made] = field(default_factory=list)
    kept: list[Kept] = field(default_factory=list)
    against: dict[tuple[str, str], None] = field(default_factory=dict)
    before: dict[tuple[str, str], None] = field(default_factory=dict)
    error: tuple[str, str, tuple[Instead, ...]] | None = None
    report: Report = field(default_factory=Report)
    #: The exit status, once it has ended.
    status: int | None = None


_NOW: ContextVar[Told | None] = ContextVar("the build being recorded", default=None)


@contextlib.contextmanager
def recording() -> Iterator[Told]:
    """The build that runs inside is recorded."""
    told = Told()
    token = _NOW.set(told)
    try:
        yield told
    finally:
        _NOW.reset(token)


def held_to(stage: str, report: Report) -> None:
    """The checks ran: at which stage, and what they found."""
    if (told := _NOW.get()) is not None:
        told.stage, told.checked = stage, report.ok
        found(report)


def found(report: Report) -> None:
    """What the build found of a document as it made it, or the checks before it. A finding
    said already, as one the checks and the putting together of the sources both make, is
    said once."""
    if (told := _NOW.get()) is not None:
        new = tuple(one for one in report.findings if one not in told.report.findings)
        told.report = told.report.merge(Report(new, report.counts))


def made(path: Path, kind: str) -> None:
    """A file was written."""
    if (told := _NOW.get()) is not None:
        told.made.append(Made(path, kind, told.checked))


def kept(file: Path, copy: Path, *, known: bool, importable: bool, force: bool,
         says: str) -> None:  # fmt: skip
    """A file someone changed was copied before it is written over: said at once, whatever the
    build then does, and told."""
    print(says)
    if (told := _NOW.get()) is not None:
        told.kept.append(Kept(file, copy, known, importable, force, says))


def in_mode(mode: str, why: str | None = None) -> None:
    """How the citations are written; and, where the build chose it itself, why."""
    if (told := _NOW.get()) is not None:
        told.mode, told.mode_why = mode, why


def in_latex(asked: bool) -> None:
    """The document is LaTeX's, whose citations are text whether `--offline` was `asked`."""
    in_mode("offline", None if asked else IN_A_PDF)


def not_to_send(code: str, says: str) -> None:
    """The document is not to be sent as it is, and why."""
    if (told := _NOW.get()) is not None:
        told.against[code, says.strip()] = None


def before_sending(code: str, says: str) -> None:
    """What is still to be done before the document is sent."""
    if (told := _NOW.get()) is not None:
        told.before[code, says.strip()] = None


def stopped(code: str, says: str, *instead: Instead) -> None:
    """The build stops, and why."""
    if (told := _NOW.get()) is not None:
        told.error = (code, says.strip(), instead)


def refused(status: int, code: str, says: str, *instead: Instead) -> int:
    """The build stops: said on standard error, and the exit status it ends with."""
    print(f"manuscript-guard: {says}", file=sys.stderr)
    stopped(code, says, *instead)
    return status


def step(key: str) -> None:
    """Say, under `serve`, that this step of the build has started."""
    from manuscript_guard.streams import in_a_job

    if in_a_job():
        from manuscript_guard.auditing import progress

        progress.step(key)


def code_of(exc: Exception, otherwise: str) -> str:
    """Why a build that raised `exc` stopped; `otherwise` where its class does not say."""
    from manuscript_guard.build import document
    from manuscript_guard.build.kept import NotKept
    from manuscript_guard.build.latex import LatexMissing
    from manuscript_guard.contracts import ContractError

    classes = ((document.PandocMissing, NO_PANDOC), (LatexMissing, NO_LATEX),
               (document.ZoteroNotReady, NO_ZOTERO), (document.DocumentHeldOpen, HELD_OPEN),
               (document.MisreadError, MISREAD), (ContractError, PROJECT),
               ((OSError, NotKept), NOT_WRITTEN))  # fmt: skip
    return next((code for cls, code in classes if isinstance(exc, cls)), otherwise)


def raised(exc: BaseException) -> None:
    """The build ended with an error `cli.main` says."""
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.confidential import Confidential
    from manuscript_guard.contracts import ContractError
    from manuscript_guard.diagnostics import crashes

    if isinstance(exc, Confidential):
        stopped(IN_CONFIDENCE, str(exc))
    elif isinstance(exc, (BuildError, ContractError)) or crashes.on_purpose(exc):
        stopped(code_of(exc, BUILD), str(exc))
    else:
        stopped(UNEXPECTED, f"{type(exc).__name__}: {exc}")


def _format(path: Path) -> str:
    return "folder" if path.is_dir() else path.suffix.lstrip(".").lower() or "file"


def _said(code: str, says: str) -> dict[str, str]:
    return {"code": code, "says": lines_withheld(says)}


def kept_as_json(one: Kept) -> dict[str, Any]:
    """A changed file and its copy, as `build --json` says them and `respond --word --json` does."""
    return {"file": os.path.abspath(one.file), "copy": os.path.abspath(one.copy),
            "known": one.known, "importable": one.importable, "force": one.force,
            "says": lines_withheld(one.says)}  # fmt: skip


def document(told: Told) -> dict[str, Any]:
    """The build as `build --json` says it."""
    ok = told.status == 0
    built = [{"path": os.path.abspath(one.path), "kind": one.kind,
              "format": _format(one.path),
              "checked": one.checked}
             for one in told.made if one.path.exists()]  # fmt: skip
    against = list(told.against)
    error = None
    if told.error is not None:
        code, says, instead = told.error
        against.append((STOPPED, says))
        error = {**_said(code, says),
                 "instead": [{"says": one.says, "values": one.values} for one in instead]}
    paper = any(one["kind"] == MANUSCRIPT for one in built)
    if ok and not paper and not against:
        against.append((NO_PAPER, NOWHERE))
    return {
        "ok": ok,
        "stage": told.stage,
        "mode": told.mode,
        "mode_why": None if told.mode_why is None else lines_withheld(told.mode_why),
        "built": built,
        "kept": [kept_as_json(one) for one in told.kept],
        "sendable": ok and paper and not against,
        "not_sendable": [_said(*one) for one in against],
        "before_sending": [_said(*one) for one in told.before],
        "error": error,
        # The findings and the counts as `check --json` gives them, from what gives it them.
        **{name: value for name, value in json.loads(told.report.to_json()).items()
           if name in ("counts", "findings")},
    }  # fmt: skip


def as_json(told: Told) -> str:
    """What `build --json` prints. In ASCII, for the reason `Report.to_json` gives."""
    return json.dumps(document(told), indent=2, ensure_ascii=True)
