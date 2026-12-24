"""A LaTeX paper as `audit` reads it: an entry file and the tree it inputs.

A `.tex` named is an entry. Its folder's `.tex`, `.sty` and `.cls` files are the files its
`\\input`s are looked for in (`structure.read_tree`), as they are for a project's `main.tex`.
In a folder given, every file with `\\documentclass` is an entry, audited as a paper of its
own: an old draft, a cover letter or a template written in LaTeX is one too, so name the
paper's file to audit it alone. The other files are read where an entry inputs them. A file
no entry inputs is not read, and is named under "Passed over", and so is a file a class or a
package inputs, which is the class's text and not the paper's. A file two entries input is
read once, where the first does. A Markdown or text file in an entry's folder, or in one under
it, is no paper either: it is named under "Passed over" too, unless it is named (`set_aside`).

Each file is read as G2 reads one (`gates.numbers._latex_read`): its numbers where they print,
at the `.tex` line they stand on, by the classifier's rules for a file whose headings and
items are commands. The `thebibliography` is cut as a Markdown paper's reference list is, and
named under "Not audited". Each refusal of the reader in a file the entry reads is a stretch
not read as LaTeX, so it is named under "Could not read", where `--strict` counts it. A file
the entry does not read is refused nothing: one that holds a document of its own is an entry,
or is passed over, and so is one nothing inputs (round 1 of #463).
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.keys import Notice
from manuscript_guard.said import ours, say
from manuscript_guard.text.latex.mask import NUL, Refusal
from manuscript_guard.text.latex.structure import (
    SECOND_DOCUMENT,
    Document,
    Source,
    inside_blocks,
    past_stops,
    read_tree,
)
from manuscript_guard.text.latex.tables import latex_tables
from manuscript_guard.text.latex.views import bindings, markdown_view
from manuscript_guard.text.tables import Table

#: A `\\documentclass` outside a comment, which makes a file found in a folder an entry.
_DOCUMENT_CLASS = re.compile(r"^(?:[^%\n]|\\%)*?\\documentclass(?![A-Za-z@])", re.MULTILINE)

#: The suffixes of a paper in Markdown or plain text, which a folder found to hold a LaTeX
#: paper does not read as papers (`set_aside`).
TEXT_SUFFIXES = frozenset({".md", ".markdown", ".txt"})

#: What a pandoc template prints the document's body with, `$body$` or `${body}`, outside a
#: comment, as `_DOCUMENT_CLASS` is read (round 1 of #753: one in a comment was a template).
_PANDOC_BODY = re.compile(r"^(?:[^%\n]|\\%)*?(?:\$body\$|\$\{body\})", re.MULTILINE)


@dataclass(frozen=True)
class LatexFile:
    """One file of a tree, as the audit reads it: `hidden` is what prints, NUL where nothing
    does, with the reference list blanked; `layout` the definitions' bodies."""

    path: Path
    source: Source
    hidden: str
    tables: tuple[Table, ...]
    layout: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class Tree:
    """One entry's document: the entry, its folder, and the files it reads, by their path."""

    entry: Path
    folder: Path
    document: Document
    files: tuple[tuple[Path, Source], ...]
    #: The input encoding its folder's files declare and were read in, or None for UTF-8
    #: (`text.latex.encodings`).
    encoding: str | None = None


@dataclass
class LatexRead:
    files: list[LatexFile] = field(default_factory=list)
    trees: list[Tree] = field(default_factory=list)
    unreadable: list[str] = field(default_factory=list)
    passed_over: list[str] = field(default_factory=list)
    not_audited: list[str] = field(default_factory=list)


def is_entry(path: Path) -> bool:
    """Whether a `.tex` found in a folder starts a document of its own. One that cannot be
    read, UTF-16 with no byte-order mark or a renamed .doc, says nothing of the kind, and is
    passed over: taken for an entry, it failed `--strict` beside a Markdown paper (round 2
    of #463). Named, it is an entry, and its reading fails where it fails."""
    from manuscript_guard.audit import UnreadableText, read_text

    try:
        return bool(_DOCUMENT_CLASS.search(read_text(path)))
    except (OSError, UnreadableText):
        return False


def unreadable_said(path: Path) -> str | None:
    """Why a `.tex` found in a folder cannot be read, or None where it can: what the report
    says of it, rather than that no entry inputs it or that it has no `\\documentclass`."""
    from manuscript_guard.audit import UnreadableText, read_text

    try:
        read_text(path)
    except (OSError, UnreadableText) as exc:
        said = str(exc).removeprefix(f"{path.name}: ")  # the error names the file itself
        return say("{file} could not be read, so it was not audited: {why}",
                   file=path.as_posix(), why=said)  # fmt: skip
    return None


def set_aside(papers: list[Path], found: dict[Path, Path],
              named: list[Path]) -> dict[Path, tuple[str, str]]:  # fmt: skip
    """Each Markdown or text file of a folder given that stands in the folder of a LaTeX
    paper among `papers`, or in one under it, which is not read as a paper, with that paper
    and the file, each named from the folder given: what the note that names it under "Passed
    over" says (`aside_said`) and is about, its subject. The caller makes the `Notice` where it
    adds it (`tests/test_finding_keys_source.py`). An
    arXiv bundle keeps its data and its readme as text beside the source, and the robustness
    sweep of 2026-11-21 found a 908 KB data transcript audited as a paper, 141,923 numbers
    classified in most of a 120 s budget (Basile, 2026-11-22). `found` gives each file found
    in a folder the innermost folder given that holds it, and one also in `named`, given on
    its own, is read. A LaTeX paper is a `.tex`
    with `\\documentclass` (`_sets_aside`), and sets aside only what a folder given that holds
    it holds: `audit main.tex supplement/` reads the supplement's Markdown (round 1 of #753)."""
    homes: dict[str, Path] = {}
    for paper in papers:
        if paper.suffix.lower() == ".tex" and _sets_aside(paper):
            homes.setdefault(_absolute(paper.parent), paper)
    kept = {_absolute(path) for path in named}
    aside: dict[Path, tuple[str, str]] = {}
    for path, given in found.items():
        if path.suffix.lower() not in TEXT_SUFFIXES or _absolute(path) in kept:
            continue
        home = _home(path, given, homes)
        if home is not None:
            aside[path] = (_shown(home, given), _shown(path, given))
    return aside


def aside_said(path: Path, paper: str) -> str:
    """The note on a text file that stands in the folder of the LaTeX paper `paper`."""
    return say("{file}: it is in the folder of the LaTeX paper {paper}, so it was not read as a "
               "paper; name it to audit it", file=path.as_posix(), paper=paper)  # fmt: skip


def _sets_aside(path: Path) -> bool:
    """Whether a `.tex` is a LaTeX paper whose folder sets text files aside: one with
    `\\documentclass` outside a comment, and not a pandoc template, which prints the Markdown
    paper beside it where `$body$` stands (Basile, 2026-11-22)."""
    from manuscript_guard.audit import UnreadableText, read_text

    try:
        text = read_text(path)
    except (OSError, UnreadableText):
        return False
    return bool(_DOCUMENT_CLASS.search(text)) and not _PANDOC_BODY.search(text)


def _home(path: Path, given: Path, homes: dict[str, Path]) -> Path | None:
    """The LaTeX paper of `homes` whose folder is the innermost to hold `path`, looked for
    from its own folder out to the folder given, `given`, and no higher."""
    top = _absolute(given)
    for folder in map(_absolute, path.parents):
        if folder in homes:
            return homes[folder]
        if folder == top:
            return None
    return None


def _absolute(path: Path) -> str:
    """`path` made absolute and normalised, links not followed, to compare two spellings."""
    return os.path.normcase(os.path.abspath(path))


def _shown(path: Path, given: Path) -> str:
    """`path` named from the folder given that holds it, never by its absolute path."""
    try:
        return path.relative_to(given).as_posix()
    except ValueError:
        return path.name


def read_latex(entries: list[Path], found: list[Path] = ()) -> LatexRead:
    """Each entry's tree, read; `found` the other `.tex` files a folder given held, which are
    passed over where no entry inputs them."""
    from manuscript_guard.audit import UnreadableText, read_text
    from manuscript_guard.text.latex import encodings

    read = LatexRead()
    seen: set[Path] = set()
    classed: set[Path] = set()
    folders: dict[Path, tuple[dict, dict, dict, frozenset, str | None]] = {}
    decoded: dict[tuple[Path, str], tuple[dict, dict, dict, frozenset, str | None]] = {}
    unfollowed: dict[Path, str] = {}
    inside: dict[Path, list[str]] = {}
    for entry in entries:
        folder = entry.parent
        if folder not in folders:
            folders[folder] = _gathered(folder, read_text, UnreadableText, read.unreadable)
        files, packages, classes, unreadable, _encoding = folders[folder]
        name = entry.relative_to(folder).as_posix()
        if name not in files:
            continue
        # The encoding the entry's tree declares, read once with each declaration as
        # UTF-8's so that none stops the reading (round 2 of #637).
        named = encodings.in_tree(read_tree(
            {path: encodings.as_utf8(text) for path, text in files.items()}, name,
            packages={path: encodings.as_utf8(text) for path, text in packages.items()},
            unreadable=unreadable, classes=classes), {**files, **packages})  # fmt: skip
        if named:
            files, packages, classes, unreadable, _encoding = decoded.setdefault(
                (folder, named), _gathered(folder, read_text, UnreadableText, [], named))
        document = read_tree(files, name, packages=packages, unreadable=unreadable,
                             classes=classes)  # fmt: skip
        mine = []
        for source in document.sources:
            if source.loose:
                continue
            path = folder / source.path
            mine.append((path, source))
            if path in seen:
                continue
            seen.add(path)
            read.files.append(_file(path, source))
            read.not_audited += [
                Notice(say("{file}: lines {first}-{last}, read as the reference list",
                           file=path.name, first=source.text.count("\n", 0, start) + 1,
                           last=source.text.count("\n", 0, end) + 1),
                       f"{Path(source.path).as_posix()} reference list {at}")
                for at, (start, end) in enumerate(source.reading.references, 1)
            ]
        read.trees.append(Tree(entry, folder, document, tuple(mine), named))
        unfollowed = {**_unfollowed(document, files, name, folder), **unfollowed}
        for path, blocks in _inside_blocks(document, files, name, folder).items():
            inside.setdefault(path, []).extend(blocks)
        classed.update(folder / path for path in document.classes)
        # A refusal counts only in a file the entry reads. One that holds a document of its
        # own is an entry, or passed over, and so is one nothing inputs: refused there, each
        # was said not to be read though it was, or failed --strict as passed over.
        texts = {source.path: source.text for source in document.sources if not source.loose}
        stops = _stops(document)
        ends = {where: line for where, line in stopped([read.trees[-1]])}
        for where, refusal in document.refusals:
            if where not in texts or refusal.code == SECOND_DOCUMENT:
                continue
            text = texts[where]
            line = text.count("\n", 0, refusal.offset) + 1
            if refusal.end >= 0:
                # A block skipped to its end, and the file read on past it (2026-11-13).
                read.unreadable.append(say(
                    "{file}: {lines} skipped, which no check read: {why}", file=where,
                    lines=_lines(text, refusal), why=ours(refusal.message)))  # fmt: skip
                continue
            # One the tree makes, an input it cannot follow or an encoding, leaves the file
            # read past it (round 1 of #637: it was said not to be).
            read.unreadable.append(say(
                "{file}: not read past line {line}, which is not read as LaTeX, so no check read "
                "what follows it in the file: {why}" if (where, refusal) in stops else
                "{file}, line {line}: {why}; the rest of the file was read to line {end}, past "
                "which it was not" if where in ends else
                "{file}, line {line}: {why}; the rest of the file was read",
                file=where, line=line, why=ours(refusal.message), end=ends.get(where),
            ))  # fmt: skip
    for path in sorted({*found, *(p for folder in folders for p in folder.rglob("*.tex"))}):
        if path in seen or path in entries:
            continue
        read.passed_over += _passed_over(path, folders, classed, unfollowed, inside)
    return read


def _passed_over(path: Path, folders: dict, classed: set[Path], unfollowed: dict,
                 inside: dict) -> list[Notice]:  # fmt: skip
    """The note on a .tex file of a folder given that no entry reads, if any: a Notice about
    the file (`keys`), named from the innermost folder given that holds it, never by its
    absolute path."""
    holding = [folder for folder in folders if folder in path.parents]
    inner = max(holding, key=lambda folder: len(folder.parts), default=None)
    shown = path.name if inner is None else path.relative_to(inner).as_posix()
    if path in classed:
        said = say("{file}: a class or a package the paper loads inputs it, so it is theirs and "
                   "not the paper's text, and was not read", file=path.as_posix())  # fmt: skip
    elif unreadable_said(path) is not None:
        # In an entry's folder it is named already, as what could not be read there.
        if holding:
            return []
        said = unreadable_said(path)
    elif stopped_in := unfollowed.get(path):
        # The file that inputs it may do so past where its reading stopped (round 1 of
        # #637: the advice was to input it, which the paper did).
        said = say("{file}: no file the audit read inputs it, so it was not read; {stopped}, "
                   "and what a file inputs past where it stopped is not followed",
                   file=path.as_posix(), stopped=stopped_in)  # fmt: skip
    elif blocks := inside.get(path):
        # The paper inputs it, from a block no check reads (round 1 of #674: the advice
        # was to input it, which the paper did).
        said = say("{file}: it is input only from inside a block the reader skipped ({blocks}), "
                   "so it was not read; input it outside the block, or name it",
                   file=path.as_posix(), blocks=list(dict.fromkeys(blocks)))  # fmt: skip
    else:
        said = say("{file}: no entry inputs it, so it was not read; name it, or \\input it from "
                   "the paper's main file", file=path.as_posix())  # fmt: skip
    return [Notice(said, shown)]


def _unfollowed(document: Document, files: dict, entry: str, folder: Path) -> dict[Path, str]:
    """Each file the inputs past where a file of `document` stopped reach, through the files
    they input, by its path, with where that file stopped: the inputs as the reader records
    them, a braceless `\\input` and an `\\import` among them, not one in a comment (round 3
    of #637: typed inputs in the stopped file alone were looked for). BUILD reads them by
    the same rule (`past_stops`)."""
    texts = {source.path: source.text for source in document.sources}
    return {folder / target: say("{file} was not read past line {line}", file=path,
                                 line=texts[path].count("\n", 0, stop.offset) + 1)
            for target, (path, stop) in past_stops(document, files, entry).items()}  # fmt: skip


def _inside_blocks(document: Document, files: dict, entry: str,
                   folder: Path) -> dict[Path, list[str]]:  # fmt: skip
    """Each file an `\\input` or an `\\include` inside a block the reader skipped names, by
    its path, with the block, as `file, lines A-B`: no check read the block, so the reader
    followed none of them (round 1 of #674). BUILD reads them by the same rule
    (`inside_blocks`)."""
    texts = {source.path: source.text for source in document.sources}
    return {folder / target: [say("{file}, {lines}", file=path, lines=_lines(texts[path], block))
                              for path, block in named]
            for target, named in inside_blocks(document, files, entry).items()}  # fmt: skip


def _stops(document: Document) -> set[tuple[str, Refusal]]:
    """Each refusal of `document` at which its file's reading stopped, with the file's path:
    not one the tree makes, which leaves the file read past it."""
    return {(source.path, refusal) for source in document.sources
            for refusal in source.reading.refusals}  # fmt: skip


def stopped(trees: list[Tree]) -> list[tuple[str, int]]:
    """Each file a tree reads that the reader stopped in, by its path in the folder, with the
    line it stopped on, once: what the audit's summary says, since past that line no check
    read it (Basile, 2026-11-11: it said "nothing reported" of a paper read to its preamble)."""
    said: list[tuple[str, int]] = []
    for tree in trees:
        texts = {source.path: source.text for _path, source in tree.files}
        stops = _stops(tree.document)
        for where, refusal in tree.document.refusals:
            if where not in texts or (where, refusal) not in stops:
                continue
            one = (where, texts[where].count("\n", 0, refusal.offset) + 1)
            if one not in said:
                said.append(one)
    return said


def _lines(text: str, block: Refusal) -> str:
    """The lines a skipped block runs over, its first to the one its end stands on: "line 4"
    or "lines 4-9"."""
    first = text.count("\n", 0, block.offset) + 1
    last = text.count("\n", 0, max(block.end - 1, block.offset)) + 1
    return say("line {first}" if first == last else "lines {first}-{last}", first=first,
               last=last)  # fmt: skip


def skipped(trees: list[Tree]) -> list[tuple[str, str]]:
    """Each block a tree's reader skipped in a file it reads, by the file's path in the folder,
    with the lines it runs over, once: what the audit's summary says beside where a file
    stopped, since no check read those lines (2026-11-13)."""
    said: list[tuple[str, str]] = []
    for tree in trees:
        texts = {source.path: source.text for _path, source in tree.files}
        for where, refusal in tree.document.refusals:
            if where in texts and refusal.end >= 0:
                one = (where, _lines(texts[where], refusal))
                if one not in said:
                    said.append(one)
    return said


def _gathered(folder: Path, read_text, unreadable_error, said: list[str],
              named: str | None = None):  # fmt: skip
    """The folder's `.tex`, `.sty` and `.cls` files by their path from it, the files that
    could not be read, which are named, and the input encoding they were read in: `named`,
    one of `encodings.CODECS` that an entry's tree declares, else UTF-8 (None). Read in it,
    each declaration of it is written as UTF-8's (`encodings.as_utf8`)."""
    from manuscript_guard.text.latex import encodings

    paths: list[tuple[int, str, Path]] = []
    for which, suffix in enumerate((".tex", ".sty", ".cls")):
        paths += [(which, path.relative_to(folder).as_posix(), path)
                  for path in sorted(folder.rglob(f"*{suffix}")) if path.is_file()]  # fmt: skip
    codec = encodings.CODECS[named] if named else None
    found: list[dict[str, str]] = [{}, {}, {}]
    failed: set[str] = set()
    for which, name, path in paths:
        try:
            text = read_text(path, codec)
        except (OSError, unreadable_error) as exc:
            if which == 0:
                failed.add(name)
            said.append(str(exc))
            continue
        found[which][name] = encodings.as_utf8(text) if codec else text
    return found[0], found[1], found[2], frozenset(failed), named


def _file(path: Path, source: Source) -> LatexFile:
    placeholders, _malformed = bindings(source)
    scanned = list(markdown_view(source, placeholders, blank=NUL))
    # The reference list is blanked as `gates.numbers._latex_read` blanks it: its years
    # and pages are no numbers of the paper's.
    for start, end in source.reading.references:
        for index in range(start, min(end, len(scanned))):
            if scanned[index] not in "\r\n":
                scanned[index] = NUL
    return LatexFile(path, source, "".join(scanned), tuple(latex_tables(source)),
                     source.reading.bodies)  # fmt: skip
