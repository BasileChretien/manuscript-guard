"""Producing the .docx.

Two modes, and the choice is not a preference but a fact about the machine:

**live** — pandoc with Better BibTeX's `zotero.lua`, which queries the running Zotero and
writes real `ADDIN ZOTERO_ITEM CSL_CITATION` fields. Word's Zotero plugin adopts them, so
the author can add citations by hand afterwards and refresh the bibliography. Requires
Zotero to be open.

**offline** — pandoc with `--citeproc` against the committed `references.bib` and a CSL
style. Citations are formatted text rather than live fields. This is what CI and a
co-author without Zotero get.

A third, **plain**, is no one's to send: each citation as the source writes it, `[@key]`,
and the bibliography field of a live build. It is what `import` compares a document built
live with, once each of its citation fields is read as the source wrote it.

The document is regenerated from Markdown every time, which is the whole reason numbers
cannot go stale: nothing is ever carried across by hand, so there is nothing to forget.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import urllib.error
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

from manuscript_guard.build import offline, pandoc_run
from manuscript_guard.build.styles import reference_with
from manuscript_guard.contracts._schema import read_text
from manuscript_guard.contracts.project import (
    KEEP_THE_LETTER,
    KEEP_THE_TEX,
    PAPER_FILE,
    advice,
    lost_letters,
    named,
    one_line,
    outside_maths,
    unprintable_character,
)
from manuscript_guard.findings import INFO, WARN, Finding, Report, cut
from manuscript_guard.said import say

if TYPE_CHECKING:
    from xml.etree import ElementTree as ET

GATE = "BUILD"

# Pinned to an immutable commit and verified by content hash.
#
# pandoc executes a lua filter with os and io available, so this file is code running on the
# author's machine. Fetching it from a mutable branch means whatever that branch holds on the
# day of the build. The rest of this toolkit already refuses to use a downloaded document
# that does not match a recorded hash — see reporting/fetch.py — and there is no reason the
# one download that is *executed* should be the exception.
#
# To move to a newer filter: change both constants together, having read the diff.
LUA_COMMIT = "736265327bf5673d495730a3884dafe84f450788"
LUA_URL = (
    f"https://raw.githubusercontent.com/retorquere/zotero-better-bibtex/{LUA_COMMIT}/"
    "site/content/exporting/zotero.lua"
)
LUA_SHA256 = "a9ccec3de37954ad3b66c67c2d05e41a4c7ad3a99a4cfd99e184cebb822faf02"
LUA_MAX_BYTES = 2 * 1024 * 1024

LIVE = "live"
OFFLINE = "offline"
PLAIN = "plain"

# Ours, shipped with the package, run after zotero.lua on a live build: the bibliography
# field and document preferences Word's Zotero plugin needs, which zotero.lua writes for
# LibreOffice only. See the file's header.
ZOTERO_WORD_LUA = Path(__file__).with_name("zotero_word.lua")
# Ours, run on the build `import` compares a live document with: the author's name before a
# narrative citation, as the live build printed it (`roundtrip.narrative_names`).
NARRATIVE_LUA = Path(__file__).with_name("narrative.lua")

# Also ours, run on every docx build: the paragraph after a figure is styled as its caption,
# so a reader can see where the caption ends. See the file's header and `build/styles.py`.
FIGURE_CAPTION_LUA = Path(__file__).with_name("figure_caption.lua")
# Ours, run on every docx build that cites: a heading over the reference list, unless the
# author wrote one. Before citeproc offline, and zotero_word.lua live. See the file's header.
REFERENCES_HEADING_LUA = Path(__file__).with_name("references_heading.lua")
#: The heading over the reference list where the journal's profile names none.
REFERENCES_HEADING = "References"
ZOTERO_STYLES = "http://www.zotero.org/styles/"


class BuildError(Exception):
    """The document could not be produced."""


class PandocMissing(BuildError):
    """pandoc is not installed, or not on PATH: no document can be made here."""


class LiveBuildFailed(BuildError):
    """Zotero's filter could not be had, or pandoc failed: what an offline build may not meet.
    What the sources themselves refuse, it meets too."""


class ZoteroNotReady(BuildError):
    """A live build would not get a Zotero field for every citation, said before pandoc runs:
    Zotero not running, Better BibTeX not answering in it, or a cited key not in the library."""


class MisreadError(BuildError):
    """Pandoc reads the document otherwise than the gates read its sources, so it is not
    made: see `reading.misreading`."""


class DocumentHeldOpen(BuildError):
    """The document cannot be written where it is to go: another program, Word most often,
    has it open."""


#: What pandoc's error says where another program holds the file it writes: "withBinaryFile:
#: permission denied" on Windows, "resource busy (file is locked)" where GHC locks it. The
#: name of the call is no part of it: GHC prints "withBinaryFile" for every open that fails,
#: "does not exist" for `-o` into a missing folder and "inappropriate type" for a folder,
#: whose causes pandoc's own words say (round 1 of #1017).
_NOT_WRITTEN = re.compile(r"permission denied|resource busy|locked", re.IGNORECASE)


def held_open(output: Path) -> str:
    """What the author is told where `output` cannot be written: to close it, or to build to
    another name, but for the annotated copy, the supplement and the response to the reviewers,
    which are written under their one names whatever `-o` says: `-o` names the paper's document
    only."""
    from manuscript_guard.build.response import DOCUMENT as RESPONSE
    from manuscript_guard.gates.numbers import SUPPLEMENTARY

    fixed = (ANNOTATED, f"{SUPPLEMENTARY}.docx", RESPONSE)
    elsewhere = "" if output.name in fixed else ", or build to another name with `-o`"
    again = "run `respond --word` again" if output.name == RESPONSE else "build again"
    return (f"{output} cannot be written: it is probably open in Word or another program. "
            f"Close it and {again}{elsewhere}.")  # fmt: skip


def refuse_held_open(output: Path) -> None:
    """Raise `DocumentHeldOpen` where `output` is there and cannot be opened for writing, before
    pandoc runs. Word opens a document it shows so that no other program may write it, and
    pandoc then failed with a Haskell backtrace that named neither the file nor the cause
    (Drug_Japan D31). Opened without truncating, so the document is left as it was. On a
    POSIX system an open file is not locked and this passes; what pandoc says is then read
    by `_pandoc_failed`."""
    if not output.is_file():
        return
    try:
        with output.open("r+b"):
            pass
    except PermissionError as exc:
        raise DocumentHeldOpen(held_open(output)) from exc


#: A picture that was not had, as pandoc says it: its address, then the whole request and all
#: that came of it. The hour of an answer or the number of a socket is another at each run, and
#: a system has words of its own, where the finding's key is made of its message.
_REQUEST = re.compile(
    r"(Could not fetch resource \S+): (HttpExceptionRequest .*?)(?=\n\s*Replacing image|\n\[|\Z)",
    re.DOTALL,
)
#: What came of it, after the request's closing brace: its name, and the name of what it holds.
_CAME = re.compile(r"\n\s*\}\n\s*\(?(\w+)(?: \((\w+))?")
_STATUS = re.compile(r'statusCode = (\d+), statusMessage = "([^"]*)"')
#: How much of what pandoc printed is said: some fifteen pictures it could not reach.
_WARNED = 2_000


def _why(failed: re.Match[str]) -> str:
    """The address of a picture that was not had, and one word of why: "404 Not Found",
    "ConnectionFailure". As pandoc said it, where it says it some other way."""
    address, request = failed.groups()
    came = _CAME.search(request)
    if came is None:
        return failed[0]
    name, held = came.groups()
    if name == "InternalException" and held:  # an `https://` address: its name is in there
        name = held
    status = _STATUS.search(request) if name == "StatusCodeException" else None
    return f"{address}: {' '.join(status.groups()).strip() if status else name}"


def pandoc_warned(printed: str, output: Path) -> Report:
    """What pandoc `printed` as it made `output`, as a warning at it; none where it printed
    nothing."""
    said = _REQUEST.sub(_why, printed.strip())
    if not said:
        return Report()
    return Report().with_findings(
        Finding(
            gate=GATE,
            code="pandoc-warning",
            severity=WARN,
            message=cut(said, _WARNED),
            hint="pandoc printed more than is said here" if len(said) > _WARNED else None,
            path=output,
        )
    )


def _pandoc_failed(stderr: str, output: Path) -> BuildError:
    """The error for a pandoc run that failed. Where it could not write `output`, the file
    and the likely cause, without pandoc's backtrace; under `MANUSCRIPT_GUARD_DEBUG`, with
    what pandoc said after it."""
    from manuscript_guard.diagnostics import crashes

    said = stderr.strip()
    first = said.splitlines()[0] if said else ""
    if output.name in first and _NOT_WRITTEN.search(first):
        message = held_open(output)
        if crashes.debugging():
            message += f"\npandoc said:\n{said}"
        return DocumentHeldOpen(message)
    return LiveBuildFailed(f"pandoc failed:\n{said}")


@dataclass(frozen=True)
class BuildResult:
    output: Path
    mode: str
    report: Report
    #: The keys the document cites, outside comments and code: what a live build asks
    #: Zotero for, and what `build --offline` says a live build would need.
    citations: tuple[str, ...] = ()
    #: The boxes the journal takes as files of their own, each written beside the document.
    boxes: tuple[Path, ...] = ()
    #: The SHA-256 of `output` as the build left it, for a caller that goes on to write in it
    #: (`kept.refuse_saved_since`). None where it was not recorded.
    digest: str | None = None


#: Where a live build's citations come from, said in what it tells the author to do.
_PLUGIN = "https://retorque.re/zotero-better-bibtex/"


def zotero_not_ready(found) -> tuple[str, str]:
    """Why a live build would not get a field for every citation, and what to do about it,
    from `zotero.readiness`: two phrases, the second one an instruction."""
    from manuscript_guard.zotero import BUSY, KEYS_MISSING, NO_BETTER_BIBTEX, NOT_RUNNING

    if found.state == NOT_RUNNING:
        return ("Zotero is not running, or does not answer at 127.0.0.1:23119",
                "open Zotero, with the Better BibTeX plugin installed")  # fmt: skip
    if found.state == NO_BETTER_BIBTEX:
        return ("Zotero is running and Better BibTeX does not answer in it",
                f"install Better BibTeX for Zotero ({_PLUGIN}) and restart Zotero")  # fmt: skip
    if found.state == BUSY:
        return ("Zotero is running and Better BibTeX did not answer in time (indexing, "
                "syncing or a very large library)", "wait for Zotero to finish")  # fmt: skip
    if found.state == KEYS_MISSING:
        parts, steps = [], []
        if found.missing:
            parts.append(f"the Zotero library holds no item for {_keys(found.missing)}")
            from manuscript_guard.software import KEY as TOOLKIT

            if set(found.missing) != {TOOLKIT}:
                steps.append("add each work to Zotero under that citation key, or correct the "
                             "key in the manuscript")  # fmt: skip
            if TOOLKIT in found.missing:
                steps.append(f"add the entry `manuscript-guard cite` prints to Zotero, under the "
                             f"key {TOOLKIT}")  # fmt: skip
        if found.ambiguous:
            parts.append(f"several items in it carry {_keys(found.ambiguous)}")
            steps.append("give each of those keys to one item only")
        return ("; ".join(parts), ", and ".join(steps))
    return ("Zotero holds every cited key", "")


def _keys(keys: tuple[str, ...], shown: int = 5) -> str:
    """Keys named in a sentence: the first few, and how many more."""
    named = ", ".join(f"@{key}" for key in keys[:shown])
    more = len(keys) - shown
    cited = f"{len(keys)} cited key{'' if len(keys) == 1 else 's'}"
    return f"{cited} ({named}{f' and {more} more' if more > 0 else ''})"


def _require_zotero(keys: tuple[str, ...]) -> Report:
    """Refuse a live build that would leave a citation as text, saying why (`readiness`).

    A Better BibTeX that did not answer in time is not known to fail: just after Zotero
    starts, or while it indexes, it answers slowly, and the build that worked before was
    refused (round 1 of #811). The build then runs, says so, and counts the fields it got."""
    from manuscript_guard.zotero import BUSY, client

    found = client.readiness(keys)
    if found.ready:
        return Report()
    if found.state == BUSY:
        return Report(
            (
                Finding(
                    gate=GATE,
                    code="zotero-unreadable",
                    severity=WARN,
                    message="Better BibTeX did not answer in time before the build, so whether "
                    "Zotero holds every cited key is not known; the build ran Zotero's filter "
                    "anyway, and counted its fields",
                    hint="if a citation came out as text, wait for Zotero to finish indexing "
                    "or syncing and build again",
                ),
            )
        )
    why, what = zotero_not_ready(found)
    raise ZoteroNotReady(
        f"a live build makes each citation a Zotero field, and {why}. To build live, {what}, "
        "and build again; `--offline` formats the citations as text from "
        "literature/references.bib instead."
    )


def outside_code(text: str) -> str:
    """`text` with what pandoc prints no citation in blanked, offsets kept: comments,
    listings and inline code."""
    from manuscript_guard.text.blocks import scannable
    from manuscript_guard.text.inline import code_spans

    scan = scannable(text)
    pieces, at = [], 0
    for start, end in code_spans(scan):
        pieces += [scan[at:start], " " * (end - start)]
        at = end
    return "".join([*pieces, scan[at:]])


def citation_groups(text: str) -> int:
    """How many citations pandoc reads in `text`, each a field of a live build: a group in
    brackets, whatever it holds, and each narrative citation outside one."""
    from manuscript_guard.zotero import find_citations
    from manuscript_guard.zotero.citations import bracketed

    narrative = sum(use.narrative for use in find_citations(text, Path("text.md")))
    return sum(1 for _ in bracketed(text)) + narrative


def pandoc() -> str:
    found = shutil.which("pandoc")
    if not found:
        raise PandocMissing("pandoc is not on PATH; see https://pandoc.org/installing.html")
    return found


#: A page break for a Word document, as a code span in a paragraph of its own: what the
#: warning about a layout command says to write. A code span and not a block: G2 fails a
#: raw block from `drafting` on, and the paragraph around the span is the one Word needs.
_PAGE_BREAK = '`<w:r><w:br w:type="page"/></w:r>`{=openxml}'
#: How many kinds of layout command are each warned of. Each is looked for in the text, so
#: without a limit the warnings took time with the square of their number.
_KINDS_NAMED = 20


def kinds_of(pieces: list[str] | tuple[str, ...]) -> dict[str, int]:
    """Each piece of TeX or HTML that reads the same, in the order pandoc read the first of each,
    with how many there are of it. A piece stays of its own class (`reading.Html`)."""
    kinds: dict[str, int] = {}
    for raw in pieces:
        kind = type(raw)(raw.strip())
        kinds[kind] = kinds.get(kind, 0) + 1
    return kinds


def does_nothing(
    inert: list[str] | tuple[str, ...],
    read: list[tuple[str, str]],
    built: list[str],
    output: Path | None = None,
    *,
    files: list[Path | None] | None = None,
) -> Report:
    """A warning for each layout command pandoc reads as TeX in the text, with where the
    first of its kind stands (`reading.misreading` fills `inert`).

    `\\newpage` loses no word, so the document is made, and a manuscript that held one
    before TeX in the text was refused still builds. But Word shows nothing for it, marked
    `{=latex}` or not, and an author who typed it for a page break has none.

    The build puts each warning at the document it made, `output`. `check` makes none, and
    gives `files`, the file of each of `read`: the same warning is then put at the file
    and the line it names."""
    from manuscript_guard.build.reading import located, placed

    kinds = kinds_of(inert)
    hint = say(
        "for a page break in Word, write {page_break} in a paragraph of its own; a command that "
        "is there for a PDF made elsewhere can stand in a code span marked `{{=latex}}`, and is "
        "then not warned of",
        page_break=_PAGE_BREAK,
    )
    findings = []
    for raw, times in list(kinds.items())[:_KINDS_NAMED]:
        path, line = output, None
        if files is not None:
            found = located(raw, read, built)
            path, line = (None, None) if found is None else (files[found[0]], found[1])
        findings.append(
            Finding(
                gate=GATE,
                code="tex-does-nothing",
                severity=WARN,
                message=say(
                    "{command} does nothing in a Word document, nor do {count} more like it"
                    if times > 1
                    else "{command} does nothing in a Word document",
                    command=placed(f"`{' '.join(raw.split())}`", raw, read, built),
                    count=times - 1,
                ),
                path=path,
                line=line,
                hint=hint,
            )
        )
    if len(kinds) > _KINDS_NAMED:
        findings.append(
            Finding(
                gate=GATE,
                code="tex-does-nothing",
                severity=WARN,
                message=say(
                    "{count} more kinds of layout command do nothing in a Word document either",
                    count=len(kinds) - _KINDS_NAMED,
                ),
                path=output,
                hint=hint,
            )
        )
    return Report(tuple(findings))


#: What stands between two files of a document. An empty div, which puts nothing in the
#: document, so each file starts afresh. Joined by blank lines alone, a footnote ending one
#: file took in the next file's first paragraph when that opened indented, identifier and
#: all: `tag` judges a note by the end of its own file, where nothing follows. Not a
#: comment: its `-->` closed a `<!--` left open earlier in the file, and the rest of that
#: file vanished.
_BETWEEN_FILES = "\n\n::: {}\n:::\n\n"


def document_files(project, assembled, *, supplementary: bool = False) -> list:
    """The files of one document, the paper or its supplement, in the order they are
    printed. `BuildError` where there is nothing to make that document of.

    The supplement is a separate document, never appended to the paper. Welded in, it
    counted against the journal's word limit, arrived as pages the editor had to find the
    end of, and could not be uploaded to the "supplementary material" slot every
    submission system has."""
    from manuscript_guard.gates.numbers import SUPPLEMENTARY, is_supplementary, printed_order

    manuscript_dir = project.path("manuscript")
    wanted = [a for a in assembled if is_supplementary(manuscript_dir, a.path) == supplementary]
    if supplementary and not wanted:
        raise BuildError(f"nothing under manuscript/{SUPPLEMENTARY}/ to build")
    if not supplementary and not any(a.path.name == "main.md" for a in wanted):
        raise BuildError("no manuscript/main.md to build")
    by_path = {a.path: a for a in wanted}
    return [
        by_path[path]
        for path in printed_order([a.path for a in wanted], supplementary=supplementary)
    ]


#: The note of a build citeproc formats because a work is cited by its identifier.
BY_CITEPROC = "citations-by-citeproc"


def cited_by_identifier(assembled) -> tuple[str, ...]:
    """The identifier keys the paper or its supplement cites, `@doi:...` and the like, as the
    build reads its text (`outside_code`). Any one has no Zotero item, so a live build of
    either document is one citeproc formats, and both are, as `--offline` builds them: then
    neither has two reference lists, and their numbers run as an offline build's do. A key
    pandoc cannot read in references.bib is one too (`identified`), which G7 refuses; and so
    is one a file's `nocite` names (`nocite_asks`), which only citeproc prints (round 1 of
    #1159)."""
    from manuscript_guard.gates.identifier_keys import identified
    from manuscript_guard.zotero import find_citations

    keys = {use.citekey for item in assembled
            for use in find_citations(outside_code(item.text), item.path)}  # fmt: skip
    for item in assembled:
        keys |= nocite_asks(document_nocite([item]), item.path)[1]
    return tuple(sorted(key for key in keys if identified(key) is not None))


def citeproc_note(keys: tuple[str, ...], *, supplement: bool = True) -> Finding:
    """The note that a build asked live is one citeproc formats, for the identifier keys
    `cited_by_identifier` found; naming the supplement only where the project has one
    (`supplement`, round 1 of #1159)."""
    from manuscript_guard.zotero.citations import cited_as

    # Each named as it is cited: in braces where pandoc reads it in braces alone.
    works = [cited_as(key) for key in keys[:3]]
    more = len(keys) - len(works)
    built = (say("the paper and its supplement are built as `build --offline` builds them")
             if supplement else say("the paper is built as `build --offline` builds it"))
    return Finding(
        gate=GATE, code=BY_CITEPROC, severity=INFO,
        message=say(
            "the manuscript cites {works} by its identifier, so {built}: citeproc formats every "
            "citation from literature/references.bib, and Zotero is not asked. Word's Zotero "
            "fields need every key to be Zotero's" if len(keys) == 1
            else "the manuscript cites {works} by their identifiers, so {built}: citeproc formats "
            "every citation from literature/references.bib, and Zotero is not asked. Word's "
            "Zotero fields need every key to be Zotero's",
            works=say("{works} and {count} more", works=works, count=more) if more else works,
            built=built),
        hint="for Zotero fields, add each of these works to Zotero and cite it under its "
        "Better BibTeX key",
    )  # fmt: skip


def document_text(ordered: list, prologue: str = "", epilogue: str = "") -> str:
    """The text of a document under its header: its files, each starting afresh."""
    return prologue + _BETWEEN_FILES.join(a.text for a in ordered) + epilogue


def as_read(
    ordered: list, prologue: str = "", epilogue: str = ""
) -> tuple[list[tuple[str, str]], list[str]]:
    """What a reading of a document is compared with and looked up in: each part's name
    and its text as it is on disk, and each part's text as built, in the same order."""
    read = [
        ("the build's prologue", prologue),
        *((a.path.name, read_text(a.path) if a.read is None else a.read) for a in ordered),
        ("the build's epilogue", epilogue),
    ]
    return read, [prologue, *(a.text for a in ordered), epilogue]


def abbreviations() -> frozenset[str]:
    """The words pandoc's smart typesetting puts a no-break space after, as a build reads them.

    `import` writes that space back into the source as the plain one pandoc makes it of
    again, so it needs the list pandoc really uses: the one in pandoc's user data directory
    when there is one, which pandoc reads instead of its own, and pandoc's default otherwise.
    Taken from the default alone, a no-break space typed after a word the user's pandoc does
    not treat as an abbreviation would come back plain. The build passes no `--data-dir`; if
    it ever does, this must read that directory too.
    """
    directory = user_data_dir()
    own = directory / "abbreviations" if directory is not None else None
    if own is not None and own.is_file():
        # Bytes, not text: read as text, a lone carriage return already ended a line.
        text = own.read_bytes().decode("utf-8")
    else:
        text = _pandoc_says("--print-default-data-file", "abbreviations")
    # As pandoc reads it: the byte-order mark and carriage returns dropped, and each line an
    # abbreviation exactly as written. Stripped, `e.g. ` with a stray space was on the list
    # here and not to pandoc, and a no-break space typed after "e.g." was written back plain.
    lines = text.removeprefix("\ufeff").replace("\r", "").split("\n")
    return frozenset(line for line in lines if line)


def user_data_dir(exe: str | None = None) -> Path | None:
    """Pandoc's user data directory, as pandoc itself reports it.

    Asking pandoc is what makes this right on every platform and under XDG_DATA_HOME, and
    `_pandoc_says` reads the answer as UTF-8, which is what pandoc prints: read through the
    console code page instead, a Windows account named Zoë comes back as ZoÃ« and the
    directory is silently not found. The build passes no `--data-dir`; if it ever does, this
    must read that directory too.
    """
    printed = _pandoc_says("--version", exe=exe)
    found = re.search(r"^User data directory:\s*(.+?)\s*$", printed, re.M)
    return Path(found.group(1)) if found else None


def _pandoc_says(*args: str, exe: str | None = None) -> str:
    """What pandoc prints for `args`."""
    finished = subprocess.run(
        [exe or pandoc(), *args], capture_output=True, text=True, encoding="utf-8"
    )
    if finished.returncode != 0:
        raise BuildError(f"pandoc {' '.join(args)} failed:\n{finished.stderr.strip()}")
    return finished.stdout


def relative_to_root(project, path: Path) -> str:
    """`path` as pandoc should see it when run from the project root: relative, if it can be.

    Relative because pandoc writes some of what it is given into the document, and a path
    that names the builder's home directory is not something to send to co-authors. Falls
    back to the absolute path for a file on another drive, which has no relative form.
    """
    try:
        return Path(os.path.relpath(path.resolve(), project.root.resolve())).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def beside_the_style(project, csl: Path, *, fetches: bool = False) -> str:
    """The argument that has pandoc look for a style's parent beside it. A dependent style names
    its parent, and pandoc looks for `<parent>.csl` on the resource path before it would fetch
    it: `style` keeps the parent beside the style. The working directory stays first, as it is
    by default. A parent pandoc would not find is refused, but where it `fetches`."""
    missing = None if fetches else parent_not_kept(csl, project.root)
    if missing is not None:
        address, file = missing
        raise BuildError(say(
            "the citation style {style} formats as another style does, {address}, which is not "
            "kept beside it, and a document built offline is made with nothing fetched. The "
            "document is not built: save that style as {file} in the folder {style} is in. The "
            "style the journal's profile names is kept whole by `manuscript-guard style`",
            style=csl.name, address=address, file=file))  # fmt: skip
    return f"--resource-path=.{os.pathsep}{relative_to_root(project, csl.resolve().parent)}"


def parent_not_kept(csl: Path, root: Path) -> tuple[str, str] | None:
    """The address a dependent style gives its parent, and the file pandoc looks for before it
    asks there, where that file is in none of the places it looks: the paper's folder, the
    style's and pandoc's own. None for a style that depends on none, or that does not read."""
    from manuscript_guard.safexml import UnsafeDocument, parse_xml

    try:
        address = _parent_of(parse_xml(csl.read_bytes(), what=csl.name))
    except (OSError, UnsafeDocument, ValueError):
        return None
    name = (address or "").rpartition("/")[2]
    if not name:
        return None
    file = name if "." in name else f"{name}.csl"
    if any((folder / file).is_file() for folder in (root, csl.resolve().parent)):
        return None
    own = None
    with contextlib.suppress(OSError, BuildError):
        own = user_data_dir()
    if own is not None and any((own / one / file).is_file() for one in ("csl", "csl/dependent")):
        return None
    return address, file


def _zotero_here() -> dict[str, str]:
    """The environment pandoc runs in for a live build, without `http_proxy`: pandoc sends every
    request to the proxy it names, whatever `no_proxy` says (measured, 3.9.0.2), and the filter
    asks Zotero, on this computer. What is fetched over https still goes by a proxy, the one
    `https_proxy` names or else this one; what is fetched over http is asked for directly
    (Known gaps)."""
    others = {name: value for name, value in os.environ.items()
              if name.lower() not in ("http_proxy", "https_proxy")}  # fmt: skip
    # Linux and macOS can hold both spellings, and pandoc reads the first.
    spelled = ("https_proxy", "HTTPS_PROXY", "http_proxy", "HTTP_PROXY")
    proxy = next((os.environ[name] for name in spelled if os.environ.get(name)), None)
    return others if proxy is None else {**others, "https_proxy": proxy}


def ensure_zotero_lua(cache_dir: Path) -> Path:
    """Fetch and cache Better BibTeX's pandoc filter.

    Not vendored: it belongs to Better BibTeX and tracks its behaviour, so pinning a copy
    here would mean shipping a stale one. Cached under build/, which is gitignored.
    """
    import hashlib

    path = cache_dir / "zotero.lua"
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == LUA_SHA256:
        return path

    cache_dir.mkdir(parents=True, exist_ok=True)
    print(
        f"manuscript-guard: downloading Better BibTeX's pandoc filter from\n"
        f"  {LUA_URL}\n"
        f"  pandoc executes this file. It is pinned to a commit and verified against a "
        f"recorded hash.",
    )
    try:
        request = urllib.request.Request(LUA_URL, headers={"User-Agent": "manuscript-guard"})
        with urllib.request.urlopen(request, timeout=60) as response:
            data = response.read(LUA_MAX_BYTES + 1)
    except (urllib.error.URLError, OSError) as exc:
        raise LiveBuildFailed(
            f"could not fetch zotero.lua ({exc}). Build with --offline, or place the file "
            f"at {path}"
        ) from exc

    if len(data) > LUA_MAX_BYTES:
        raise LiveBuildFailed(f"{LUA_URL} returned more than {LUA_MAX_BYTES // 1024} KB; refusing")

    digest = hashlib.sha256(data).hexdigest()
    if digest != LUA_SHA256:
        raise LiveBuildFailed(
            f"zotero.lua does not match its recorded hash.\n"
            f"  expected {LUA_SHA256}\n  got      {digest}\n"
            f"pandoc executes this file, so it is not run unverified. If Better BibTeX has "
            f"published a new filter, read the diff and update LUA_COMMIT and LUA_SHA256 "
            f"together."
        )
    path.write_bytes(data)
    return path


def _zotero_style(project) -> str | None:
    """The Zotero style id for the target journal's citation style, if its profile names one.

    A journal profile records `references: {csl: apa}`; Zotero identifies the same style as
    http://www.zotero.org/styles/apa. A full URL in the profile is used as it is.
    """
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.journal import profile_path

    slug = project.target_journal
    path = profile_path(project, slug) if slug else None
    if path is None:
        return None
    with contextlib.suppress(Exception):
        document = read_structured(path)
        csl = str(((document or {}).get("references") or {}).get("csl") or "").strip()
        if csl:
            return csl if csl.startswith("http") else ZOTERO_STYLES + csl
    return None


def references_heading(project) -> str:
    """The heading over the reference list: the target journal's, where its profile names one
    under `references.heading`, and "References" otherwise."""
    from manuscript_guard.contracts._schema import read_structured
    from manuscript_guard.gates.journal import profile_path

    slug = project.target_journal
    path = profile_path(project, slug) if slug else None
    if path is not None:
        # A profile that does not read is G4's to report; the build titles the list as any.
        with contextlib.suppress(Exception):
            document = read_structured(path)
            heading = ((document or {}).get("references") or {}).get("heading")
            if isinstance(heading, str) and one_line(heading).strip():
                return one_line(heading).strip()
    return REFERENCES_HEADING


def _references_filter(
    project, csl: Path | None = None, *, citeproc: bool = False
) -> list[str]:
    """The arguments that run `references_heading.lua`, with the heading in the metadata as
    JSON in hexadecimal, as narrative.lua takes its names; none where the style an offline
    build formats with, `csl`, prints no reference list (`prints_a_list`). `citeproc` says
    the build is one citeproc formats, which honours `suppress-bibliography`."""
    if csl is not None and not prints_a_list(csl):
        return []
    title = json.dumps(references_heading(project), ensure_ascii=False).encode("utf-8").hex()
    arguments = [
        f"--lua-filter={REFERENCES_HEADING_LUA.resolve()}",
        f"--metadata=mg-references-heading:{title}",
    ]
    if citeproc:
        arguments.append("--metadata=mg-references-citeproc:true")
    return arguments


def _local(tag: object) -> str:
    """An element's name without its namespace."""
    return str(tag).rsplit("}", 1)[-1]


def _parent_of(style: ET.Element) -> str | None:
    """The address a dependent style gives the one it formats as; None for any other."""
    link = next((node for node in style.iter() if _local(node.tag) == "link"
                 and node.get("rel") == "independent-parent"), None)  # fmt: skip
    return None if link is None else str(link.get("href", ""))


def prints_a_list(style: Path, *, parent: bool = True) -> bool:
    """Whether a CSL style prints a reference list: an independent style has a
    `<bibliography>`; a dependent one says by its parent's, which `style` keeps beside it as
    `<parent>.csl`. A note style may have none, and then citeproc fills the `refs` div with
    nothing. A style that does not read, or whose parent is not there, is taken to print one,
    as the build did before it asked."""
    from manuscript_guard.safexml import UnsafeDocument, parse_xml

    try:
        root = parse_xml(style.read_bytes(), what=style.name)
    except (OSError, UnsafeDocument, ValueError):
        return True
    # By local names, as citeproc reads a style: one written with no `xmlns` is the same.
    if any(_local(child.tag) == "bibliography" for child in root):
        return True
    address = _parent_of(root)
    if address is None:
        return False
    named = style.with_name(address.rstrip("/").rsplit("/", 1)[-1] + ".csl")
    if not parent or not named.is_file() or named == style:
        return True
    return prints_a_list(named, parent=False)


def _zotero_version() -> str | None:
    """The running Zotero's version, as Better BibTeX reports it; None if it does not answer."""
    from manuscript_guard.zotero import ZoteroUnavailable, rpc

    with contextlib.suppress(ZoteroUnavailable, AttributeError, TypeError):
        ready = rpc("api.ready", [], timeout=5)
        return str(ready.get("zotero")) if isinstance(ready, dict) and ready.get("zotero") else None
    return None


def document_language(project) -> str:
    """The language the document is given: the English `paper.yaml` declares, or English with
    no region where it declares none (Basile, 2026-10-23). Pandoc writes `en` into the .docx
    as it stands; Word 16 reads it as English with no region (LanguageID 9) and proofs it with
    its American dictionary, and citeproc takes CSL's `en-US` locale for it."""
    variant = project.english_variant
    return variant if variant in ("en-GB", "en-US") else "en"


def _word_lines(project) -> list[str]:
    """The `zotero-word` block zotero_word.lua reads: the style and locale Word should use.
    With no English declared, no locale: the filter then names CSL's default, `en-US`."""
    style = _zotero_style(project)
    if style is None:
        return []
    lines = ["zotero-word:", f'  style: "{style}"']
    if document_language(project) != "en":
        lines.append(f"  locale: {document_language(project)}")
    version = _zotero_version()
    if version:
        lines.append(f'  zotero-version: "{version}"')
    return lines


def _yaml_text(project, key: str, value: object, *, sent: bool = False) -> str:
    """`value` on one line, as a double-quoted YAML string that pandoc reads back as the
    same text.

    The title, the short title and the keywords were written between double quotation marks
    by hand. A `"` in one ended the string, and pandoc refused the header; a backslash began
    an escape, so `$\\alpha$` became the control character 7 and the document carried it in
    its properties, which Word will not open. A valid `paper.yaml` passed `check` and built
    that document. JSON's escapes are YAML's.

    The lines are folded into one first, as YAML folded them between hand-written quotation
    marks: a title holding a blank line was two paragraphs to pandoc, and the Word writer
    left it out. Only what YAML reads as the end of a line is folded (`one_line`), and the
    tab is kept. Any other control character is refused, as pandoc refused it before: one
    comes from an escape in `paper.yaml` itself, `"\\alpha"` between double quotation marks,
    and written as JSON's escape it reached the document. So are a surrogate and the two
    code points that are no character, which an escape makes too (`named`): a surrogate
    cannot be written as UTF-8, and the build ended in a traceback. `check` reports each
    first.

    TeX the document would be printed without is refused too (`outside_maths`): pandoc
    reads the value as Markdown and the Word writer keeps TeX only as maths, so
    `IFN-\\gamma release assays` was printed `IFN-release assays`. Not where the
    document was `sent` already: see `build_document`.
    """
    text = one_line(str(value))
    character = unprintable_character(text)
    if character is not None:
        raise BuildError(
            f"{project.root / PAPER_FILE}: `{key}` holds {named(character)}, which no "
            f"document can carry: {advice(character)}."
        )
    said = None if sent else outside_maths(text, keyword=key == "keywords")
    if said is not None:
        raise BuildError(f"{project.root / PAPER_FILE}: `{key}`: {said}. Note that {KEEP_THE_TEX}.")
    return json.dumps(text, ensure_ascii=False)


def document_nocite(ordered) -> tuple[str, ...]:
    """The strings the front matter of a document's files holds under `nocite`, in the files'
    order, each once, as `assemble` read them for G7's reader (`front_matter_said`); blank
    ones left out."""
    said = (value.strip() for item in ordered for value in getattr(item, "nocite", ()))
    return tuple(dict.fromkeys(value for value in said if value))


def nocite_lines(nocite: tuple[str, ...], *, one_string: bool = False) -> list[str]:
    """The header's `nocite` line for the strings a document's files declare, none where
    they declare none.

    Each file's front matter is stripped (`assemble.strip_front_matter`), and the header
    pandoc reads is the build's, so a `nocite` there printed nothing while G7 took it for
    printing. Each string is written between JSON's quotation marks, which YAML reads back
    as the same text. As a list, the strings are read one by one, as pandoc reads them in
    the files' own headers, and citeproc prints from it. Measured on pandoc 3.9, the LaTeX
    writer writes no `\\nocite` for a list, so under natbib and biblatex (`one_string`) they
    are written as one, parted by spaces. Joined, pandoc reads the citations of one string
    as it reads them alone unless the string opens what the next closes: `[@a` and `@b]`
    are still read as citations of both, while in `` `x `` and `` @b` `` the code span hides
    `@b` (DESIGN.md, Known gaps)."""
    if not nocite:
        return []
    written = " ".join(nocite) if one_string else list(nocite)
    return [f"nocite: {json.dumps(written, ensure_ascii=False)}"]


def _unread_keys():
    """The keys pandoc 3.9 reads that `zotero.find_citations` does not, measured with
    `-f markdown -t native`: one that opens with a digit or `_`, `@2019who` or `@_x`, its
    punctuation inside it only. A braced one, `@{zeta.2001}`, `find_citations` reads since
    the reading of identifier keys (`text/citekeys.py`). The `@` is not glued to a word, as
    `find_citations` reads it."""
    from manuscript_guard.zotero.citations import _NOT_GLUED

    return re.compile(
        rf"(?=-?@){_NOT_GLUED}-?@(?P<key>[0-9_](?:\w|[:.#$%&\-+?<>~/](?=\w))*)"
    )


def nocite_asks(nocite, path: Path | None = None) -> tuple[bool, frozenset[str]]:
    """Whether the strings a `nocite` holds ask for every entry, as G7 reads `@*`
    (`printed_entries.asks_every`), and the keys they name, as the build reads a citation
    (`zotero.find_citations`, outside code). A null, `~` or an address names none. A key
    pandoc reads and that reader does not (`_unread_keys`) is a key too: the text's
    citations are read by that reader, so such a key counts as one nothing cites, and the
    live build warns of it and the offline one heads the list it prints in."""
    from manuscript_guard.gates.printed_entries import asks_every
    from manuscript_guard.zotero import find_citations

    where = path or Path("nocite")
    every = any(asks_every(said) for said in nocite)
    read = [outside_code(said) for said in nocite]
    keys = {use.citekey for text in read for use in find_citations(text, where)}
    keys |= {found["key"] for text in read for found in _unread_keys().finditer(text)}
    return every, frozenset(keys)


def nocite_not_live(ordered, cited) -> Report:
    """A warning for each file of a live build's document whose front matter declares a
    `nocite` that asks for a work nothing in the text cites: every entry, or a key the
    document's citations (`cited`) do not name. Better BibTeX's `zotero.lua` does not read
    `nocite`, and the bibliography field Zotero fills lists only the works cited, so those
    works are left out. A `nocite` of keys the text cites leaves nothing out."""
    findings = []
    for item in ordered:
        every, keys = nocite_asks(document_nocite([item]), item.path)
        uncited = sorted(keys - set(cited))
        if not (every or uncited):
            continue
        what = (say("every entry of references.bib") if every
                else say("{works}, which nothing cites", works=[f"@{key}" for key in uncited]))
        findings.append(Finding(
            gate=GATE,
            code="nocite-not-live",
            severity=WARN,
            message=say(
                "this file's front matter declares `nocite`, which asks for {works}, and a live "
                "build leaves out the works nothing cites: Better BibTeX's filter does not read "
                "`nocite`, and the bibliography field Zotero fills lists only the works cited",
                works=what,
            ),
            path=item.path,
            hint="`manuscript-guard build --offline` prints them; or cite each one in the text",
        ))
    return Report().with_findings(*findings)


def _front_matter(
    project,
    *,
    supplementary: bool = False,
    live: bool = False,
    sent: bool = False,
    nocite: tuple[str, ...] = (),
) -> str:
    """A YAML header carrying the title and the Zotero settings the filter reads, and the
    `nocite` of the document's files (`nocite_lines`).

    What the author wrote is read by pandoc as Markdown, as the text is: `*E. coli*` is in
    italics, and TeX outside `$` would be left out, which is why it is refused (`_yaml_text`).

    `sent` is for a document that was built already and is built again to be compared with:
    see `build_document`.
    """
    # What `check` reports and a build that skips the check would print: an escape in
    # `paper.yaml` that takes the first letter of a word. What YAML made of it is a line
    # break like any other, so it is looked for in the file.
    lost = [] if sent else lost_letters(project.root / PAPER_FILE)
    if lost:
        first = lost[0]
        raise BuildError(
            f"{project.root / PAPER_FILE}: `{first.where}`, line {first.line}: {first.said}. "
            f"To keep the letter, {KEEP_THE_LETTER}."
        )
    from manuscript_guard.titles import printed_setting

    # Each binding its display, as the text's are (Drug_Japan D4).
    title = printed_setting(project, "title")
    if supplementary:
        title = f"Supplementary material for: {title}"
    lines = ["---", f"title: {_yaml_text(project, 'title', title, sent=sent)}"]
    # The short title and keywords belong to the paper. A supplement carrying the paper's
    # running head reads, in a journal's system, as a second copy of the paper.
    short = None if supplementary else printed_setting(project, "short_title")
    if short:
        lines.append(f"subtitle: {_yaml_text(project, 'short_title', short, sent=sent)}")
    # `keywords: 5` raised here under `--skip-checks`, and one word where a list is expected
    # was printed letter by letter; see `Project.keywords`.
    keywords = None if supplementary else project.keywords
    if keywords:
        printed = ", ".join(_yaml_text(project, "keywords", k, sent=sent) for k in keywords)
        lines.append(f"keywords: [{printed}]")
    lines += [
        f"lang: {document_language(project)}",
        "zotero:",
        "  client: zotero",
        "  scannable-cite: false",
        "  author-in-text: true",
    ]
    lines += nocite_lines(nocite)
    if live:
        lines += _word_lines(project)
    lines += ["---", ""]
    return "\n".join(lines)


@contextlib.contextmanager
def _reference(build_dir: Path, given: Path | None, *, code_link: bool = False
               ) -> Iterator[Path]:  # fmt: skip
    """The reference document this build hands pandoc, and its removal if this build made it.
    `code_link` adds the style of a display's link to its script, which a build holding none
    leaves out, so that the document is the one it was before there were links.

    A generated one is this build's own file, named by `mkstemp`: one shared name meant two
    builds of a project at once - or a build and an `import`, which builds twice - truncated
    the file the other was reading, or deleted it under it.

    It is removed from the moment it exists, not from the pandoc call onwards, because what
    comes between can fail: `reference_with` on an author's `reference.docx` that is not a
    .docx, and the offline branch on a missing bibliography. A process killed outright cannot
    clean up after itself, and that is in DESIGN.md's Known gaps rather than fixed by deleting
    files this build does not own.
    """
    if given is not None:
        yield given
        return
    cache = build_dir / ".cache"
    cache.mkdir(parents=True, exist_ok=True)
    handle, named = tempfile.mkstemp(prefix="reference-", suffix=".docx", dir=cache)
    os.close(handle)
    made = Path(named)
    try:
        yield reference_with(pandoc(), made, code_link=code_link)
    finally:
        # Suppressed, because a removal that fails must not become the build's error: a file
        # held for an instant by a scanner or a sync client raised PermissionError out of this
        # `finally`, which replaced the sentence the build was already failing with, and after
        # a successful pandoc run it left the document built but unstamped and unrecorded. A
        # file that cannot be removed is left behind instead, as Known gaps says.
        with contextlib.suppress(OSError):
            made.unlink(missing_ok=True)


def build_document(
    project,
    assembled,
    *,
    mode: str = LIVE,
    csl: Path | None = None,
    output: Path | None = None,
    reference_doc: Path | None = None,
    stamp: bool = True,
    prologue: str = "",
    epilogue: str = "",
    supplementary: bool = False,
    verify_reading: bool = True,
    sent: bool = False,
    narrative: dict[str, str] | None = None,
    fetches: bool = False,
) -> BuildResult:
    """Make the document.

    `sent` is for `import`, which builds again a document that was sent, to compare the one
    that came back with it. A refusal newer than that document is not made: the header is
    written as the sent one's was, an escape that takes a letter and TeX outside dollar
    signs included, since refusing there kept back a document a co-author was holding.
    `check` and the next build still refuse it.

    Pandoc fetches a picture the text names by a web address in a live build alone, and where
    `fetches` is given: `import` compares a returned document with one built again, and without
    the picture its paragraph would read as changed. Any other build refuses what it would have
    fetched (`offline`).

    `stamp` writes the record of which text the document was built from, and there must be
    exactly one document carrying it: the annotated copy passes `stamp=False`.

    `verify_reading` asks pandoc first whether it reads the sources
    as the gates do (`reading.misreading`), and whether it reads TeX in the text that the
    Word writer would leave out, which is refused, or TeX that is only layout, which is
    warned of. Two builds go without: `import`, rebuilding a
    document already sent in order to compare the returned one with it, since refusing
    there stranded a document a co-author was holding; and the annotated copy, which is for
    the author to read, not to send, and whose marks `annotate` has pandoc check as it
    makes them.

    A Word file someone changed since it was built is copied to a name of its own before it is
    written over or taken away (`kept`), but for `sent`, which builds in a scratch folder. A
    caller that goes on to write in what is built here says so to `kept` itself."""
    from manuscript_guard.build import kept
    from manuscript_guard.gates.numbers import SUPPLEMENTARY

    keep = not sent
    fetches = fetches or mode == LIVE

    build_dir = project.path("build")
    build_dir.mkdir(parents=True, exist_ok=True)
    output = output or build_dir / (f"{SUPPLEMENTARY}.docx" if supplementary else "manuscript.docx")
    # Asked first: a misreading below takes the old document away, which a document held
    # open refuses too.
    refuse_held_open(output)
    # Named after its output, so the annotated build does not overwrite the intermediate
    # the ordinary one just wrote - two builds, two sources, and either can be read after.
    source = build_dir / f"{output.stem}.md"

    ordered = document_files(project, assembled, supplementary=supplementary)
    # A box the journal takes as a file of its own is left out of the paper, in every build
    # of it: `import` compares a returned document with one built the same way.
    apart: list = []
    if not supplementary:
        from manuscript_guard.build.apart import SetApartError, set_apart

        try:
            ordered, apart = set_apart(project, ordered)
        except SetApartError as exc:
            raise BuildError(str(exc)) from exc
        from manuscript_guard.build.apart import box_path

        for box in apart if stamp and not sent else ():
            refuse_held_open(box_path(output, box.id))
    body = document_text(ordered, prologue, epilogue)
    # Printed by citeproc only. Better BibTeX's filter does not read `nocite`, so a live
    # build warns instead, below; the plain build `import` compares a live document with
    # stands in for that build, and leaves the works out as it does.
    nocite = document_nocite(ordered)
    header = _front_matter(
        project,
        supplementary=supplementary,
        live=mode == LIVE,
        sent=sent,
        nocite=nocite if mode == OFFLINE else (),
    )
    source.write_text(header + body, encoding="utf-8", newline="\n")
    from manuscript_guard.zotero import find_citations

    cites = bool(find_citations(body, source))
    printed = outside_code(body)
    keys = tuple(sorted({use.citekey for use in find_citations(printed, source)}))
    # Asked before pandoc runs: a live build of a document Zotero cannot make every field of
    # ran, and said only "If Zotero is not running", whatever the reason was.
    unknown = _require_zotero(keys) if mode == LIVE and keys else Report()

    # Pandoc runs from the project root and is given paths relative to it wherever it may
    # write them into the document. The document goes to co-authors, and it used to carry
    # the builder's home directory twice: `--bibliography` is metadata, which the Word writer
    # stores as a document property, and a figure linked by absolute path is recorded as the
    # picture's description. Everything else it is handed is made absolute, so the change of
    # directory cannot make a relative argument mean a different file.
    root = project.root.resolve()

    from manuscript_guard.build.reading import TexLeftOut, misreading

    read, built = as_read(ordered, prologue, epilogue)
    inert: list[str] = []
    differs = (
        misreading(header + body, header, read, pandoc(), root, built=built, inert=inert)
        if verify_reading
        else None
    )

    def take_back(*documents: Path) -> None:
        # The document from the last build is not this source's, and left in build/ it is
        # the one a co-author would be sent, or `submit` would pack.
        for document in documents:
            if document.resolve().is_relative_to(build_dir.resolve()):
                if keep:
                    kept.take_away(project, document)
                for stale in (document, document.with_name(document.name + SOURCE_STAMP)):
                    if stale.is_file():
                        stale.unlink()

    if differs is not None:
        take_back(output)
        if isinstance(differs, TexLeftOut):
            # The one misreading `check` asks pandoc about too (`tex_check`). The build
            # comes to it where the check was skipped, where the finding is not yet due, and
            # where pandoc took longer over the text than `check` waits: said without that
            # condition, the sentence was false of a text `check` had just passed.
            raise MisreadError(
                f"pandoc reads {differs}. The gates that read the sources counted it as "
                "printed, so the document is not built; `check` reports it too where "
                "pandoc reads the text in the time `check` gives it, and fails for it from "
                "`drafting` on."
            )
        raise MisreadError(
            f"pandoc reads {differs}. The gates judged the sources as they read them, so "
            "the document is not built; `check` cannot see this, and the build asks pandoc."
        )
    # Each box's too, whose text the paper no longer holds.
    if apart and stamp and not sent and verify_reading:
        from manuscript_guard.build.apart import misread

        said = misread(apart, document_language(project), pandoc(), root)
        if said is not None:
            take_back(output, *(box_path(output, box.id) for box in apart))
            raise MisreadError(said)
    from manuscript_guard.build.elsewhere import refuse_elsewhere

    # Whatever `verify_reading` compared, a text it did not may hold metadata of its own.
    refuse_elsewhere(header + body, root, pandoc(), settings=not verify_reading,
                     offline=not fetches)  # fmt: skip
    # And each box's, before the paper is written: a box is made after it.
    for box in apart if stamp and not sent else ():
        refuse_elsewhere(box.text, root, pandoc(), offline=not fetches)
    command = [pandoc(), "--standalone", str(source.resolve()), "-o", str(output.resolve())]
    from manuscript_guard.build.code_links import holds_a_link

    with _reference(build_dir, reference_doc, code_link=holds_a_link(body)) as reference:
        command += [
            f"--reference-doc={reference.resolve()}",
            f"--lua-filter={FIGURE_CAPTION_LUA.resolve()}",
        ]
        report = does_nothing(inert, read, built, output).merge(unknown)
        if mode == LIVE:
            report = report.merge(nocite_not_live(ordered, keys))
            command += [f"--lua-filter={ensure_zotero_lua(build_dir / '.cache').resolve()}"]
            # A document with no citations gets no bibliography field (a supplement of tables),
            # and no heading over one. The heading goes first: the field takes the place of the
            # `refs` div it is put before.
            if cites:
                command += _references_filter(project)
                command += [f"--lua-filter={ZOTERO_WORD_LUA.resolve()}"]
        elif mode == PLAIN:
            # No citeproc and no Zotero: a citation prints as the source writes it, a
            # narrative one after the author's name the live build printed (`narrative`).
            if narrative:
                # In hexadecimal, so that the command line carries it whatever the names hold,
                # and pandoc reads it as the string it is. See narrative.lua.
                names = json.dumps(narrative, ensure_ascii=False).encode("utf-8").hex()
                command += [
                    f"--lua-filter={NARRATIVE_LUA.resolve()}",
                    f"--metadata=mg-narrative:{names}",
                ]
            # As the live build has them, which this one stands in for.
            if cites:
                command += _references_filter(project)
                command += [f"--lua-filter={ZOTERO_WORD_LUA.resolve()}"]
        else:
            bib = project.path("literature") / "references.bib"
            # The toolkit's own entry, where it is cited and held by nothing: the author need
            # not add one for an offline build (`software.py`).
            from manuscript_guard import software
            from manuscript_guard.gates.citations import bib_keys

            added = software.added_bibliography(bib_keys(project), keys, build_dir / ".cache")
            if not bib.exists() and not (added is not None and set(keys) == {software.KEY}):
                raise BuildError(
                    f"{bib} does not exist; run `manuscript-guard sync-bib` with Zotero open"
                )
            if added is not None:
                report = report.with_findings(Finding(
                    gate=GATE, code="toolkit-entry-added", severity=INFO, path=output,
                    message=say(
                        "{work} is cited and literature/references.bib holds no entry for it: the "
                        "build added its own, of this version", work=f"@{software.KEY}"),
                    hint="`manuscript-guard cite` prints it, to add to Zotero under that key; a "
                    "live build needs it there",
                ))  # fmt: skip
            # Before citeproc, which runs where it stands among the filters: the list is given
            # its place, under the author's heading of it where there is one, and its heading.
            # A document that cites nothing prints one where its files' `nocite` names a work.
            # Only there: the filter runs before citeproc, and heads the `refs` div whether
            # citeproc fills it or not, so a `nocite: null` was headed over an empty list.
            every, named = nocite_asks(nocite)
            if cites or every or named:
                command += _references_filter(project, csl, citeproc=True)
            command.append("--citeproc")
            command += [f"--bibliography={relative_to_root(project, one)}"
                        for one in (bib, added) if one is not None and one.exists()]  # fmt: skip
            if csl is not None:
                command += [f"--csl={relative_to_root(project, csl.resolve())}"]
                command.append(beside_the_style(project, csl, fetches=fetches))

        # Here and not sooner: a build refused above leaves the file and makes no copy.
        if keep:
            kept.make_way(project, output)
        env = None if fetches else offline.environment()
        finished = pandoc_run.run(command, cwd=root,
                                  env=_zotero_here() if mode == LIVE else env)  # fmt: skip
        refusal = None if fetches else offline.stopped(finished.stderr)
        if refusal is not None:
            if finished.returncode == 0:
                # Written, with a description where the picture would be.
                for made_without in (output, output.with_name(output.name + SOURCE_STAMP)):
                    made_without.unlink(missing_ok=True)
            raise refusal
        made = kept.written(project, output) if keep and finished.returncode == 0 else None
        boxes: list[Path] = []
        in_boxes = Report()
        # Not for `import`'s reference nor the annotated copy: one file of each box, beside
        # the document that may be sent.
        if finished.returncode == 0 and apart and stamp and not sent:
            from manuscript_guard.build.apart import write_boxes

            try:
                boxes, in_boxes = write_boxes(
                    project, apart, output, reference, pandoc(), document_language(project),
                    fetches=fetches,
                )  # fmt: skip
            except SetApartError as exc:
                raise BuildError(str(exc)) from exc
    if finished.returncode != 0:
        raise _pandoc_failed(finished.stderr, output)
    report = report.merge(pandoc_warned(finished.stderr, output)).merge(in_boxes)
    # A document that cites nothing has no fields to find, and warning that its citations
    # will be plain text only taught the author to ignore the warning.
    if mode == LIVE and cites:
        report = report.merge(_verify_live_fields(output, citation_groups(printed)))
    # Not the annotated copy: the stamp is what `check` reads to decide whether the
    # document a co-author opens is current, and there must be exactly one such document.
    if stamp:
        # First: stamped, a paper saved meanwhile is said to be of the present sources, and it
        # holds the old text.
        kept.refuse_saved_since(project, output, made)
        _stamp_source(project, output)
        for box in boxes:
            _stamp_source(project, box)
        if not supplementary and not sent:
            from manuscript_guard.build.apart import sweep

            sweep(project, output, boxes, SOURCE_STAMP)
        # And inside the file, where it can survive being emailed. The sidecar answers
        # "is my build current"; this answers "which text were these edits made against",
        # which is the question the moment a co-author sends the document back.
        # With what each paragraph identifier names, so an import can tell an identifier
        # that still names its paragraph from one that has come to name another. Only the
        # paragraphs this document carries, in its order: one of them that is missing when
        # the document comes back was deleted in Word, and a supplement's are elsewhere.
        with contextlib.suppress(Exception):
            from manuscript_guard.gates.review import document_digest
            from manuscript_guard.roundtrip import (
                RecordNotWritten,
                paragraph_order,
                paragraph_record,
                stamp_into,
                write_printed,
            )

            record = paragraph_record(project)
            cited = _cited(mode, csl, cites)
            paragraphs = {
                name: record[name] for name in paragraph_order(output) if name in record
            }
            digest = document_digest(project)
            # And what each block printed, in a file beside the build that the document
            # names: see `roundtrip.PRINTED_PROPERTY`. Only of a document built into build/,
            # which is one that may be sent: `import` builds the source to compare with, into
            # a scratch folder, and recorded, every import left two files behind.
            printed = None
            if output.resolve().is_relative_to(build_dir.resolve()):
                # A build that produced the document must not fail over its record, and must
                # not keep quiet about it either: without it the import refuses more, and
                # nothing said why. The document names the record all the same where its
                # name is known, so that the import of it says the record is missing.
                try:
                    printed = write_printed(
                        build_dir,
                        output,
                        digest,
                        supplementary=supplementary,
                        cited=cited,
                        style=None if csl is None else _style_place(project, csl),
                    )
                except RecordNotWritten as exc:
                    printed = exc.name
                    report = report.merge(_record_not_written(output, exc))
                except Exception as exc:
                    report = report.merge(_record_not_written(output, exc))
            stamp_into(output, digest, paragraphs, printed, cited)
        if keep:
            made = kept.written(project, output)
        # A document that may be sent names none of its authors where the review is blind.
        if not sent:
            from manuscript_guard.build.blinding import check_blinded
            from manuscript_guard.build.hidden_text import check_hidden_text

            report = report.merge(check_blinded(project, output))
            # Nor text its reader does not see, which a model reading it reads.
            report = report.merge(check_hidden_text(output))
            for box in boxes:
                report = report.merge(check_blinded(project, box))
                report = report.merge(check_hidden_text(box))
    return BuildResult(output=output, mode=mode, report=report, citations=keys,
                       boxes=tuple(boxes), digest=made)  # fmt: skip


def _cited(mode: str, csl: Path | None, cites: bool) -> str:
    """How the document's citations were made, as it records it (`roundtrip.CITED_PROPERTY`):
    "live" where they are Zotero's fields, "offline" and the style's digest where `--csl`
    named one, "offline" for the default style."""
    from manuscript_guard.roundtrip import LIVE_CITATIONS, OFFLINE_CITATIONS, style_digest

    if mode == LIVE and cites:
        return LIVE_CITATIONS
    if mode == OFFLINE and csl is not None:
        return f"{OFFLINE_CITATIONS} {style_digest(csl)}"
    return OFFLINE_CITATIONS


def _style_place(project, csl: Path) -> str:
    """Where the style was, as the record keeps it: from the project's root where it is in
    the project, so that a copy of the project finds it; whole where it is not."""
    found = csl.resolve()
    try:
        return found.relative_to(project.root.resolve()).as_posix()
    except ValueError:
        return found.as_posix()


def _record_not_written(output: Path, reason: Exception) -> Report:
    """What the build says when it could not write the record of what a document printed
    (`roundtrip.write_printed`): a warning, since the document itself is as it should be."""
    return Report(
        (
            Finding(
                gate=GATE,
                code="record-not-written",
                severity=WARN,
                message=say(
                    "the record of what {file} printed could not be written beside it, under "
                    "records/: {error}",
                    file=output.name,
                    error=str(reason),
                ),
                path=output,
                hint=(
                    "`import` reads a document less exactly without its record, and refuses "
                    "more; rebuild once the build folder can be written to, and send that "
                    "document"
                ),
            ),
        )
    )


SOURCE_STAMP = ".source.sha256"
#: The name of the annotated copy in `build/`, the one document built without a stamp: G1's
#: freshness check leaves it out by this name (Drug_Japan D21).
ANNOTATED = "manuscript.annotated.docx"


def _stamp_source(project, output: Path) -> None:
    """Record which manuscript this document was built from.

    Nothing linked the two, so a `build/manuscript.docx` sitting beside changed sources was
    not reported by anything: edit the manuscript, do not rebuild, and `check` passes over a
    document that still holds the old number. It is the .docx a co-author opens and a
    journal receives, which makes it the worst file in the project to leave unexamined.

    `document_digest`, not `manuscript_digest`: the numbers in the document come from
    `results/`, so a re-run analysis with untouched prose is the commoner way for a build to
    go stale, and the first version of this check could not see it at all.
    """
    from manuscript_guard.gates.review import document_digest

    # Written to a neighbour and renamed into place. `write_text` truncates first, so a
    # build interrupted between the truncate and the write left an empty stamp beside a
    # perfectly good document — and an empty stamp reads as a digest of "", which does not
    # match, so the next `check` reports the document stale and the author rebuilds a
    # document that was never wrong. `os.replace` is atomic on both platforms.
    #
    # A build that produced the document must not fail over its receipt.
    stamp = output.with_name(output.name + SOURCE_STAMP)
    with contextlib.suppress(OSError):
        pending = stamp.with_name(stamp.name + ".tmp")
        pending.write_text(
            f"{document_digest(project)}  {output.name}\n", encoding="utf-8", newline="\n"
        )
        os.replace(pending, stamp)


def _fields_in_notes(docx: Path) -> int:
    """The Zotero fields of a document's footnotes and endnotes, which pandoc writes into
    parts of their own: a citation in a note was counted as text (round 1 of #811)."""
    import zipfile

    found = 0
    with contextlib.suppress(OSError, zipfile.BadZipFile), zipfile.ZipFile(docx) as archive:
        names = set(archive.namelist())
        for part in ("word/footnotes.xml", "word/endnotes.xml"):
            if part in names:
                found += archive.read(part).decode("utf-8", "replace").count("ZOTERO_ITEM")
    return found


def _verify_live_fields(docx: Path, citations: int = 1) -> Report:
    """Confirm the citations really are Zotero fields, not text that looks like them: as many
    fields as the source has `citations` (`citation_groups`).

    Worth checking rather than assuming: the filter fails quietly when Zotero is closed,
    and the resulting document looks fine until someone clicks Refresh in Word and every
    citation disappears. Counting only whether there were any passed a document in which
    some citations were fields and the rest text.
    """
    import zipfile

    try:
        xml = zipfile.ZipFile(docx).read("word/document.xml").decode("utf-8", "replace")
    except (OSError, KeyError, zipfile.BadZipFile) as exc:
        return Report(
            (
                Finding(
                    gate=GATE,
                    code="docx-unreadable",
                    message=say("could not inspect the built document: {error}", error=str(exc)),
                    path=docx,
                ),
            )
        )

    fields = xml.count("ZOTERO_ITEM") + _fields_in_notes(docx)
    if fields >= citations:
        return Report(counts={"zotero_fields": fields})
    if fields:
        text = citations - fields
        return Report(
            (
                Finding(
                    gate=GATE,
                    code="no-live-citations",
                    severity=WARN,
                    message=say(
                        "{count} of the {total} citations is plain text, not Zotero fields: "
                        "Word's Zotero plugin will not refresh them"
                        if text == 1
                        else "{count} of the {total} citations are plain text, not Zotero fields: "
                        "Word's Zotero plugin will not refresh them",
                        count=text,
                        total=citations,
                    ),
                    path=docx,
                    hint="`check` names each cited key Zotero does not hold; open Zotero and "
                    "rebuild, or build with --offline deliberately",
                ),
            ),
            counts={"zotero_fields": fields},
        )
    return Report(
        (
            Finding(
                gate=GATE,
                code="no-live-citations",
                severity=WARN,
                message="the document has no Zotero fields; citations will be plain text",
                path=docx,
                hint="open Zotero and rebuild, or build with --offline deliberately",
            ),
        ),
        counts={"zotero_fields": 0},
    )
