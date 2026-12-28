"""A LaTeX manuscript's files as `\\input` joins them (DESIGN.md, "LaTeX manuscripts").

The entry file is read first, and each file it inputs where its `\\input` stands, depth
first: that order is the order the build prints. A file starts in the state its `\\input`
stands in: body or preamble, inside the environments open there, and under the headings in
force there, so that `p < 0.05` in a file input under `\\section{Methods}` is read under
Methods. A path resolves from the entry file's folder, as TeX resolves it, with `.tex` added
where it has no suffix. The import package's `\\import{folder}{file}` names the file in that
folder of the manuscript's, and `\\subimport{folder}{file}` the file in that folder under the
one the file it stands in was imported from. An `\\input` in an imported file that the entry
file's folder does not hold is looked for in the folder it was imported from, as the package
has LaTeX look for it.

Refused, where the `\\input` stands: a path not written out in full, one outside the
manuscript or under a folder set aside, a file that is not there, and a file that inputs
itself. A bare name input from the preamble that the manuscript does not hold, such as
`\\input{glyphtounicode}`, is the distribution's, and is passed over as a package is. A file
input twice is read once, where it is first input. A package of the author's,
`\\usepackage{macros}` with `macros.sty` beside the entry file, is read as preamble with `@` a
letter; `mgvalues.sty`, which the tool writes, is not. A `.tex` file nothing inputs is read as
loose body under no heading, and is warned of.

Two kinds of file the paper does not input are not read at all. A file that a class or a
package the paper loads inputs, by a path written out in full, is the class's, as a list
of journals a journal's class ships beside the paper is: the class is read for the files it
inputs and the packages it loads, and nothing else of it. A file that holds a document of
its own, its own `\\begin{document}`, is another document, never the main text: it is
refused, since the supplement is the one at `supplementary/main.tex`.
"""

from __future__ import annotations

import posixpath
import re
from bisect import bisect_left, bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path

from manuscript_guard.said import say
from manuscript_guard.text.latex.commands import IMPORTS, PACKAGE_COMMANDS, PLACED
from manuscript_guard.text.latex.mask import Heading, Input, Reading, Refusal, read

ENTRY = "main.tex"
SUPPLEMENT_ENTRY = "supplementary/main.tex"
#: The values file the tool writes, never read as the author's package.
VALUES = "mgvalues"
_NOT_WRITTEN_OUT = set("\\#$%{}~")
#: A comment in a class or a package: an unescaped `%` to the end of its line, the
#: backslashes before it kept.
_COMMENT = re.compile(r"(?<!\\)((?:\\\\)*)%[^\n]*")
#: What a class or a package loads, by a name written out in braces: another class or
#: package, or a file it inputs, `\\input`, LaTeX's `\\@input` and `\\InputIfFileExists`, or
#: TeX's `\\input name` without braces.
_LOADS = re.compile(
    r"\\(?P<how>RequirePackage|RequirePackageWithOptions|usepackage|LoadClass"
    r"|LoadClassWithOptions)[ \t]*(?:\r?\n[ \t]*)?(?:\[[^\]]*\][ \t]*(?:\r?\n[ \t]*)?)?"
    r"\{(?P<names>[^{}]*)\}"
    r"|\\(?:@?input@?|InputIfFileExists\*?|include)[ \t]*(?:\r?\n[ \t]*)?\{(?P<path>[^{}\n]*)\}"
    r"|\\@?input[ \t]+(?P<bare>[^\s{}\\%]+)"
)
#: A command that defines another, by what holds what it defines past its name and its
#: options: `one` braced group, `two` (an environment's code, or a document command's
#: argument specification and code) or `three`, or TeX's `tex` parameter text and a group,
#: past a name that is a command or, for `\\@namedef` and expl3's `c` forms, braced. That
#: code runs where the command is used, not where it stands (rounds 1 and 2 of #445).
_DEFINES = re.compile(
    r"\\(?:(?P<one>(?:re)?newcommandx?|providecommand|DeclareRobustCommand"
    r"|(?:re)?newrobustcmd|providerobustcmd|cs[gex]?def)"
    r"|(?P<two>(?:re)?newenvironment|provideenvironment"
    r"|(?:New|Renew|Provide|Declare)(?:Expandable)?DocumentCommand)"
    r"|(?P<three>(?:New|Renew|Provide|Declare)DocumentEnvironment)"
    r"|(?P<tex>[gex]?def|protected@[ex]def|@namedef"
    r"|cs_(?:new|g?set)(?:_protected)?(?:_nopar)?:[Nc]p?[nxe]))(?![A-Za-z@_:])\*?"
)
#: What a defining command's name after `\\let\\name` stands for: it is copied, not used.
_LET = re.compile(r"\\let[ \t]*\\(?:[A-Za-z@]+|.)[ \t]*=?[ \t]*\Z")
_SPACE = re.compile(r"\s*")
_CONTROL = re.compile(r"\\(?:[A-Za-z@]+|.)", re.DOTALL)
#: The classes whose document is part of another's, printed in it: a `standalone` picture,
#: which the paper places by `\\includestandalone` or as the PDF compiled from it, and a
#: part in the `subfiles` class, which the paper places by `\\subfile` (round 2 of #445).
_PARTS = frozenset({"standalone", "subfiles"})
#: The code a file that holds a document of its own is refused with.
SECOND_DOCUMENT = "tex-second-document"


@dataclass(frozen=True)
class Source:
    """One file of the document: its text, how it reads, the headings over its start, the
    headings in force after each file it inputs, which that file's own headings change, the
    environments its `\\input` stands in, which it is read inside, the file each of its
    inputs names, by where the input stands, as the tree resolved it, and the folder the
    import package imported it from, "" where it imported none (`_target`)."""

    path: str
    text: str
    reading: Reading
    under: tuple[Heading, ...] = ()
    loose: bool = False
    resumes: tuple[tuple[int, tuple[Heading, ...]], ...] = ()
    environments: tuple[str, ...] = ()
    targets: tuple[tuple[int, str], ...] = ()
    imported: str = ""

    def chain_at(self, offset: int) -> tuple[Heading, ...]:
        """The headings in force at `offset` of this file: those it started under, its own,
        and those a file it input left in force where its `\\input` ends. Where an `\\input`
        ends and a heading starts at one offset, the heading comes after (round 1 of #385:
        `\\input{a}\\section{B}` lost B). Found by bisection in the chains worked out once,
        since G2 asks at every number (step 4)."""
        starts, chains = self._chains
        before = bisect_left(starts, offset)
        return chains[before - 1] if before else self.under

    @cached_property
    def _chains(self) -> tuple[list[int], list[tuple[Heading, ...]]]:
        """Where the headings in force change, and what they are from there on."""
        events = sorted(
            [(heading.start, heading, ()) for heading in self.reading.headings]
            + [(end, None, after) for end, after in self.resumes],
            key=lambda event: (event[0], event[1] is not None),
        )
        chain, starts, chains = self.under, [], []
        for start, heading, after in events:
            chain = _folded(chain, heading) if heading is not None else after
            starts.append(start)
            chains.append(chain)
        return starts, chains


def _folded(chain: tuple[Heading, ...], heading: Heading) -> tuple[Heading, ...]:
    """`chain` with `heading` closing the ones of its level or below, then added."""
    return (*(kept for kept in chain if kept.level < heading.level), heading)


def _starts_under(chain: tuple[Heading, ...]) -> tuple[Heading, ...]:
    """The headings a file input at a point starts under: those in force there."""
    return chain


def _resumed(before: tuple[Heading, ...], after: tuple[Heading, ...]) -> tuple[Heading, ...]:
    """The headings in force past an `\\input`: those the input file left in force, its own
    headings with them, as LaTeX reads them on in the file that input it."""
    return after


def _distributed(put: Input) -> bool:
    """An `\\input` from the preamble of a bare name the manuscript does not hold, such as
    `\\input{glyphtounicode}`: TeX finds it in its distribution, as it finds a package, and it
    is not the author's (round 1 of #385: it was refused). So is TeX's form without braces,
    `\\input glyphtounicode`, whose path is the name up to a space (`mask._BARE_PATH`); one
    the manuscript holds, `\\input macros`, is followed (Known gaps, 2026-10-27)."""
    name = put.path.strip()
    bare = not set(name) & (_NOT_WRITTEN_OUT | {"/"}) and not name.startswith(("_", "."))
    return not put.body and bare and put.via == "input"


class _Anything(dict):
    """A folder that holds every file, for asking whether a path is one only its absence
    keeps from being read."""

    def __contains__(self, key: object) -> bool:
        return True


def _pictured(entry: str, put: Input) -> bool:
    """An `\\includestandalone` of a picture whose `.tex` the manuscript does not hold, by a
    path written out in full inside it: the standalone package places the image compiled from
    it, which no gate reads, as `\\includegraphics` places one."""
    return put.via == "includestandalone" and resolve(entry, put.path, _Anything())[0] is not None


def part(text: str) -> bool:
    """Whether a file is a part another document places: one in a class of `_PARTS` that
    opens its own `\\begin{document}`."""
    reading = read(text)
    classes = {name for kind, name in reading.declared if kind == "class"}
    return reading.body_start > 0 and bool(classes & _PARTS)


def _placed(reading: Reading, text: str) -> Reading:
    """A part's reading where the paper places it: what its preamble and the end of its
    document hold, which the package that places it passes over, is TeX's to pass over
    (`unprinted`), and what the preamble loads, inputs, declares, defines, encodes or
    comments is not the paper's. So the submission folder writes its body in the place of
    the command.

    The commands a part defines, told to every file of the tree, are those its body defines,
    read from the body alone: told of its preamble's as well, main's own `\\x` was refused
    for the part's `\\def\\x#1.{...}`, and a part's `\\providecommand{\\keywords}` made main's
    `\\keywords` the author's (round 1 of #452)."""
    start, length = reading.body_start, len(reading.masked)
    end = reading.body_end if reading.body_end >= 0 else length

    def inside(at: int) -> bool:
        return start <= at < end

    if reading.delimited or reading.own or reading.literal or reading.no_short:
        # The body, in its places, with the preamble and what follows it as spaces.
        body = read("".join(ch if ch == "\n" or inside(at) else " "
                            for at, ch in enumerate(text)), body=True)  # fmt: skip
        defined = {"delimited": body.delimited, "own": body.own, "literal": body.literal,
                   "no_short": body.no_short}  # fmt: skip
    else:
        defined = {}
    return replace(
        reading,
        inputs=tuple(put for put in reading.inputs if inside(put.offset)),
        packages=tuple(loaded for loaded in reading.packages if inside(loaded[0])),
        declared=(),
        comments=tuple(span for span in reading.comments if inside(span[0])),
        bindings=tuple(found for found in reading.bindings if inside(found.start)),
        graphics=tuple(found for found in reading.graphics if inside(found[0])),
        encodings=tuple(at for at in reading.encodings if inside(at)),
        unprinted=((0, start), *(span for span in reading.unprinted if inside(span[0])),
                   *(((end, length),) if end < length else ())),
        **defined,
    )


def _target(
    entry: str, put: Input, imported: str, files: Mapping[str, str]
) -> tuple[str | None, str, str]:
    """The file an input names, or None and why not, and the folder the file it names is
    imported from: `imported` is the one the file the input stands in was imported from, ""
    for the entry file's. An `\\input` keeps it, and is looked for there where the entry
    file's folder does not hold it; an `\\import` and a `\\subimport` name a new one."""
    if put.via not in IMPORTS:
        target, why = resolve(entry, put.path, files)
        if target is None and imported and put.path.strip():
            found, _why = resolve(entry, posixpath.join(imported, put.path), files)
            if found is not None:
                return found, "", imported
        return target, why, imported
    if not put.path.strip():
        said = say("a folder and a file are not both written in braces after it: write "
                   "{command}{{folder}}{{file}}", command=f"\\{put.via}")
        return None, said, imported
    folder = put.folder if put.via == "import" else posixpath.join(imported, put.folder)
    target, why = resolve(entry, posixpath.join(folder, put.path), files)
    under = posixpath.normpath(folder)
    return target, why, "" if under == "." else under


@dataclass(frozen=True)
class Document:
    """The files in the order the build prints them, loose ones after, and every refusal with
    the file it is in; and the files a class or a package inputs, which are not read
    (`_classes`); and every `.tex` file it was read from, by path, a second document and a
    class's among them, which `past_stops` and `inside_blocks` resolve an input among, as
    `audit` gives them the folder's."""

    sources: tuple[Source, ...]
    refusals: tuple[tuple[str, Refusal], ...]
    classes: tuple[str, ...] = ()
    files: Mapping[str, str] = field(default_factory=dict, compare=False, repr=False)

    @property
    def loose(self) -> tuple[str, ...]:
        return tuple(source.path for source in self.sources if source.loose)


def resolve(entry: str, written: str, files: Mapping[str, str]) -> tuple[str | None, str]:
    """The file an `\\input` names, from the entry file's folder, or None and why not."""
    if not written.strip():
        return None, say("no path is written in braces after it: write \\input{{path}}")
    if set(written) & _NOT_WRITTEN_OUT:
        return None, say("the path {path} is not written out in full", path=repr(written))
    name = written.strip()
    if not posixpath.splitext(name)[1]:
        name += ".tex"
    joined = posixpath.normpath(posixpath.join(posixpath.dirname(entry), name))
    if posixpath.isabs(name) or joined.startswith("../") or joined == "..":
        return None, say("{path} is outside the manuscript folder", path=written)
    if any(part.startswith(("_", ".")) for part in joined.split("/")):
        return None, say("{path} is under a folder set aside, whose name starts with '_' or '.'",
                         path=written)
    if joined not in files:
        return None, say("{path} is not in the manuscript folder", path=joined)
    return joined, ""


def read_tree(
    files: Mapping[str, str],
    entry: str = ENTRY,
    *,
    packages: Mapping[str, str] | None = None,
    unreadable: frozenset[str] = frozenset(),
    classes: Mapping[str, str] | None = None,
) -> Document:
    """The document `entry` begins, its files given by path; `packages` the `.sty` files and
    `classes` the `.cls` files the manuscript holds; `unreadable` files that could not be
    read, reported elsewhere and passed over. A command one file defines with delimited
    parameters, or one the reader knows that a file's preamble or the author's package
    defines again, is refused where another uses it, and a command of a class's front matter one
    file defines is the author's in another, so a tree that defines either is read twice, the
    second time with every file told of them. A file nothing inputs defines nothing the
    document uses (round 2)."""
    styles = (packages or {}, classes or {})
    document = _read_tree(files, entry, styles, unreadable, _Told())
    tree = [source for source in document.sources if not source.loose]
    delimited = frozenset(name for source in tree
                          for name in source.reading.delimited)  # fmt: skip
    own = frozenset(name for source in tree for name in source.reading.own)
    literal = tuple(pair for source in tree for pair in source.reading.literal)
    no_short = frozenset(name for source in tree for name in source.reading.no_short)
    if not delimited and not own and not literal and not no_short:
        return replace(_encoded(document), files=files)
    # A package's command a file defines is the author's only where no file loads the
    # package: one loaded in another file makes it defined again (2026-10-23).
    loaded = frozenset(name for source in tree for _at, name in source.reading.packages)
    own = frozenset(name for name in own
                    if not set(PACKAGE_COMMANDS.get(name, ())) & loaded)  # fmt: skip
    told = _Told(delimited, own, literal, loaded, no_short)
    document = _read_tree(files, entry, styles, unreadable, told)
    # A package's command a file defined as the author's is the reader's where another file
    # loads the package, and so defined again there: its uses are refused in every file, so
    # the tree is read once more, each file told of it (2026-11-11).
    again = frozenset(name for source in document.sources if not source.loose
                      for name in source.reading.delimited) - delimited  # fmt: skip
    if again:
        told = _Told(delimited | again, own, literal, loaded, no_short)
        document = _read_tree(files, entry, styles, unreadable, told)
    return replace(_encoded(document), files=files)


@dataclass(frozen=True)
class _Told:
    """What each file of a tree is told of the others: the commands they define with
    delimited parameters, the commands that are the author's, those defined with a parameter
    text and no parameter, the packages they load, and the headings they define as the CVPR
    and ICCV author kit does, which take no short title."""

    delimited: frozenset[str] = frozenset()
    own: frozenset[str] = frozenset()
    literal: tuple[tuple[str, str], ...] = ()
    loaded: frozenset[str] = frozenset()
    no_short: frozenset[str] = frozenset()

    def read(self, text: str, **given) -> Reading:
        return read(text, delimited=self.delimited, own=self.own, literal=self.literal,
                    loaded=self.loaded, no_short=self.no_short, **given)  # fmt: skip


def _past_token(text: str, at: int) -> int:
    """Where the command or the sign at `at` ends: a control word, or one character."""
    word = re.match(r"\\[A-Za-z@]+", text[at : at + 300])
    return at + (word.end() if word else 1)


def read_past_stop(source: Source) -> list[Reading]:
    """What the reader finds past each place it stopped in `source`, read on from past the
    command or sign it stopped at, at the file's own offsets, where TeX goes on: the inputs
    and the comments there, on the same line too (rounds 3 and 4 of #637). No gate reads
    it; it says what is not followed and what TeX declares."""
    readings, reading, text, at = [], source.reading, source.text, -1
    while reading.refusals and (at := _past_token(text, max(reading.refusals[0].offset,
                                                            at + 1))) < len(text):  # fmt: skip
        reading = read(" " * at + text[at:], body=0 <= reading.body_start <= at)
        readings.append(reading)
    return readings


def past_stops(document: Document, files: Mapping[str, str],
               entry: str = ENTRY) -> dict[str, tuple[str, Refusal]]:  # fmt: skip
    """Each file of `files` that the inputs past where a file of `document` stopped reach,
    through the files they input, by its path, with the file that stopped and the refusal it
    stopped at: the inputs as the reader records them, a braceless `\\input` and an
    `\\import` among them, not one in a comment, and each by a path written out in full
    (`resolve`), not one a command builds, looked for as the tree looks for it, from the
    folder its file was imported from (`_target`; round 1 of #716: from the root, so that
    what `\\subimport{chapters/}{intro}` reached was looked for beside the entry). `audit`
    says each is not followed (round 3 of #637), and BUILD names them in that refusal's
    finding (Basile, 2026-11-21, "Fold the warnings")."""
    reached = {source.path for source in document.sources if not source.loose}
    found: dict[str, tuple[str, Refusal]] = {}
    for source in document.sources:
        if source.loose or not source.reading.refusals:
            continue
        stop = source.reading.refusals[0]
        pending = [(put, source.imported) for past in read_past_stop(source)
                   for put in past.inputs]  # fmt: skip
        while pending:
            put, imported = pending.pop()
            target, _why, folder = _target(entry, put, imported, files)
            if target is not None and target not in reached:
                reached.add(target)
                found[target] = (source.path, stop)
                pending += [(inner, folder) for inner in read(
                    files[target], body=put.body, environments=put.environments).inputs]
    return found


#: An `\\input` or an `\\include` with its path in braces, as a skipped block holds one.
_BLOCK_INPUT = re.compile(r"\\(?:input|include)(?![A-Za-z@])\s*\{([^{}\n]*)\}")
#: A comment, to its line's end, which inputs nothing.
_BLOCK_COMMENT = re.compile(r"(?<!\\)%[^\n]*")


def inside_blocks(document: Document, files: Mapping[str, str],
                  entry: str = ENTRY) -> dict[str, list[tuple[str, Refusal]]]:  # fmt: skip
    """Each file of `files` that an `\\input` or an `\\include` inside a block the reader
    skipped names, by a path in braces written out in full, by its path, with each file and
    block that names it: no check reads the block, so the reader followed none of them.
    `audit` names the block for each (round 1 of #674), and BUILD names them in that block's
    finding (round 1 of #716)."""
    said: dict[str, list[tuple[str, Refusal]]] = {}
    for source in document.sources:
        if source.loose:
            continue
        for block in source.reading.skipped:
            held = _BLOCK_COMMENT.sub(lambda found: " " * len(found.group(0)),
                                      source.text[block.offset : block.end])  # fmt: skip
            for put in _BLOCK_INPUT.finditer(held):
                at = block.offset + put.start()
                written = Input(at, at + len(put.group(0)), put.group(1).strip(), True, ())
                target = _target(entry, written, source.imported, files)[0]
                if target is not None:
                    said.setdefault(target, []).append((source.path, block))
    return said


def _encoded(document: Document) -> Document:
    """`document` with an input encoding other than UTF-8 that a file of its tree sets, which
    the reader accepts since that file is ASCII, refused where another file of the tree is
    not: TeX reads every file in it (2026-10-23)."""
    tree = [source for source in document.sources if not source.loose]
    other = next((source.path for source in tree if not source.text.isascii()), None)
    if other is None:
        return document
    said = say("the input encoding is not UTF-8, in which {file} is read", file=other)
    refused = [(source.path, Refusal("tex-refused", at, said, kind="encoding"))
               for source in tree for at in source.reading.encodings]  # fmt: skip
    return Document(document.sources, (*document.refusals, *refused),
                    document.classes) if refused else document  # fmt: skip


def _classes(
    entry: str, tree: list[Source], files: Mapping[str, str],
    styles: tuple[Mapping[str, str], Mapping[str, str]],
) -> frozenset[str]:  # fmt: skip
    """The `.tex` files a class or a package the tree loads inputs, and the files they input
    in turn: a class's, not the author's text, though the manuscript folder holds them, as a
    journal's class holds a list of its journals in a file it inputs. A class or a package
    counts where the manuscript holds it, found as LaTeX finds it, from the entry file's
    folder; its comments are passed over, and so is a path it builds with a command, which
    names no file here, and a load inside a definition's body, which runs where the command
    is used and may print there (`_bodies`). A file the tree inputs too is the tree's
    (`_theirs`)."""
    packages, classes = styles
    folder = posixpath.dirname(entry)

    def held(name: str, suffix: str, among: Mapping[str, str]) -> list[str]:
        path = posixpath.normpath(posixpath.join(folder, name.strip() + suffix))
        return [path] if name.strip() and path in among else []

    todo = [path for source in tree for kind, name in source.reading.declared if kind == "class"
            for path in held(name, ".cls", classes)]  # fmt: skip
    todo += [path for source in tree for _at, name in source.reading.packages
             for path in held(name, ".sty", packages)]  # fmt: skip
    texts = {**files, **packages, **classes}
    done: set[str] = set()
    inputs: set[str] = set()
    while todo:
        path = todo.pop()
        if path in done:
            continue
        done.add(path)
        text = _COMMENT.sub(r"\1", texts[path])
        bodies = _bodies(text)
        starts = [start for start, _end in bodies]
        for load in _LOADS.finditer(text):
            before = bisect_right(starts, load.start()) - 1
            if before >= 0 and load.start() < bodies[before][1]:
                continue
            if load["names"] is not None:
                among = classes if load["how"].startswith("LoadClass") else packages
                suffix = ".cls" if among is classes else ".sty"
                todo += [found for name in load["names"].split(",")
                         for found in held(name, suffix, among)]  # fmt: skip
                continue
            target, _why = resolve(entry, load["path"] or load["bare"] or "", files)
            if target is not None:
                inputs.add(target)
                todo.append(target)
    return _theirs(frozenset(inputs), tree)


def _theirs(inputs: frozenset[str], tree: list[Source]) -> frozenset[str]:
    """Of the files a class inputs, those the tree does not read: one the paper inputs too
    is the paper's, read where the paper inputs it."""
    return inputs - {source.path for source in tree}


def _bodies(text: str) -> list[tuple[int, int]]:
    """Where each definition in a class's or a package's text holds what it defines, in
    order, from the brace that opens it to past the one that closes it: what is there runs
    where the command is used, so an `\\input` in it is not the class's own but whatever
    file uses the command's (round 1 of #445: `\\newcommand{\\abstracttext}{\\input{abstract}}`
    in a package made the paper's abstract the package's). A body that is not closed runs to
    the end of the text. A definition inside a body is part of it."""
    spans: list[tuple[int, int]] = []
    at, opens = 0, True
    while (found := _DEFINES.search(text, at)) is not None:
        at = found.end()
        if _LET.search(text, max(found.start() - 80, 0), found.start()):
            continue
        if found["tex"]:
            at = _SPACE.match(text, at).end()
            name = _CONTROL.match(text, at)
            if name is None and text.startswith("{", at):
                at = _closing(text, at)
            opened = _next_brace(text, name.end() if name else at) if opens else -1
            if opened < 0:  # nor is there one for any after it, which would look as far
                opens = False
                continue
            at = _closing(text, opened)
            spans.append((opened, at))
            continue
        groups = 1 if found["one"] else 2 if found["two"] else 3
        at = _SPACE.match(text, at).end()
        name = _CONTROL.match(text, at)
        at = name.end() if name else _closing(text, at) if text.startswith("{", at) else at
        while text.startswith("[", at := _SPACE.match(text, at).end()):
            at = _closing(text, at, "[", "]")
        opened = at
        for _group in range(groups):
            at = _SPACE.match(text, at).end()
            if not text.startswith("{", at):
                break
            at = _closing(text, at)
        if at > opened:
            spans.append((opened, at))
    return spans


def _next_brace(text: str, at: int) -> int:
    """Where the first `{` from `at` stands, not one a backslash escapes, or -1."""
    while at < len(text):
        if text[at] == "\\":
            at += 2
            continue
        if text[at] == "{":
            return at
        at += 1
    return -1


def _closing(text: str, opened: int, opener: str = "{", closer: str = "}") -> int:
    """Past the `closer` that closes the `opener` at `opened`, braces balanced inside it and
    an escaped one passed over, or the end of the text where none does."""
    depth, at = 0, opened
    while at < len(text):
        char = text[at]
        if char == "\\":
            at += 2
            continue
        if char == "{" and opener != "{":
            at = _closing(text, at)
            continue
        if char == opener:
            depth += 1
        elif char == closer:
            depth -= 1
            if depth == 0:
                return at + 1
        at += 1
    return len(text)


def own_document(text: str) -> int:
    """Where a file opens a document of its own, at its `\\begin{document}`, or -1 where it
    opens none: read as an entry file is, it opens in its preamble and does not read on as
    body, so a `\\begin{document}` in a comment, a listing or an `\\iffalse` block opens none.
    One refused in that preamble before it reaches a `\\begin{document}` opens none either:
    it is read past its refusal, which fails it, as a file nothing inputs is (round 1 of
    #445: it was taken for a second document at its first character and not read). Nor does
    a `standalone` picture or a `subfiles` part, which the paper prints (`_PARTS`)."""
    reading = read(text)
    if reading.body_start <= 0:
        return -1
    if {name for kind, name in reading.declared if kind == "class"} & _PARTS:
        return -1
    return max(text.rfind("\\begin", 0, reading.body_start), 0)


def _read_tree(
    files: Mapping[str, str],
    entry: str,
    styles: tuple[Mapping[str, str], Mapping[str, str]],
    unreadable: frozenset[str],
    told: _Told,
) -> Document:
    """`read_tree`, each file told what `told` holds."""
    packages = styles[0]
    known = {**files, **dict.fromkeys(unreadable, "")}
    sources: list[Source] = []
    refusals: list[tuple[str, Refusal]] = []
    seen: set[str] = set()

    def visit(
        path: str,
        body: bool | None,
        environments: tuple[str, ...],
        under: tuple[Heading, ...],
        chain: tuple[str, ...],
        imported: str = "",
        placed: bool = False,
    ) -> tuple[Heading, ...]:
        """Read one file and the files it inputs, where they stand, and give the headings
        in force at its end; `imported` the folder it was imported from (`_target`), and
        `placed` whether a command of `PLACED` places it, a part then read past its preamble
        (`_placed`)."""
        text = files[path]
        if placed and part(text):
            reading = _placed(told.read(text, body=None, environments=environments), text)
        else:
            reading = told.read(text, body=body, environments=environments)
        place = len(sources)
        sources.append(Source(path, text, reading, under, environments=environments,
                              imported=imported))  # fmt: skip
        # A block skipped is the tree's refusal: the file is read on past it, and the paper,
        # whose gates read nothing of it, still fails BUILD (Basile, 2026-11-13).
        refusals.extend((path, refusal) for refusal in sorted(
            (*reading.skipped, *reading.refusals), key=lambda refusal: refusal.offset))
        for _at, name in reading.packages:
            style = posixpath.join(posixpath.dirname(entry), f"{name}.sty")
            if name != VALUES and style in packages and style not in seen:
                seen.add(style)
                package = told.read(packages[style], body=False, package=True)
                sources.append(Source(style, packages[style], package))
                refusals.extend((style, refusal) for refusal in package.refusals)
        events = sorted(
            [(heading.start, heading, None) for heading in reading.headings]
            + [(put.offset, None, put) for put in reading.inputs],
            key=lambda event: event[0],
        )
        current, resumes, targets = under, [], []
        for _start, heading, put in events:
            if heading is not None:
                current = _folded(current, heading)
                continue
            target, why, folder = _target(entry, put, imported, known)
            if target in unreadable or (target is None and _distributed(put)):
                continue
            if target is None and _pictured(entry, put):
                continue
            if target is None:
                refusals.append((path, Refusal("tex-refused", put.offset, why,
                                               kind="input-not-followed")))  # fmt: skip
                continue
            if target in chain:
                said = say("{file} inputs itself, through {chain}", file=target,
                           chain=" > ".join((*chain, target)))
                refusals.append((path, Refusal("tex-refused", put.offset, said,
                                               kind="input-cycle")))  # fmt: skip
                continue
            targets.append((put.offset, target))
            if target in seen:
                continue
            seen.add(target)
            after = visit(target, put.body, put.environments, _starts_under(current),
                          (*chain, target), folder, put.via in PLACED)  # fmt: skip
            current = _resumed(current, after)
            resumes.append((put.end, current))
        sources[place] = Source(path, text, reading, under, resumes=tuple(resumes),
                               environments=environments, targets=tuple(targets),
                               imported=imported)  # fmt: skip
        return current

    if entry in files:
        seen.add(entry)
        visit(entry, None, (), (), (entry,))
    classes = _classes(entry, sources, files, styles)
    for path in sorted(files):
        if path in seen or path in classes:
            continue
        text = files[path]
        begins = own_document(text)
        if begins >= 0:
            said = say("{file} holds a document of its own, with its own \\begin{{document}}, "
                       "and is not read as part of {entry}'s", file=path, entry=entry)
            refusals.append((path, Refusal(SECOND_DOCUMENT, begins, said)))
            continue
        reading = told.read(text, body=True, loose=True)
        sources.append(Source(path, text, reading, loose=True))
        refusals.extend((path, refusal) for refusal in reading.refusals)
    return Document(tuple(sources), tuple(refusals), tuple(sorted(classes)))


def read_document(manuscript_dir: Path, *, supplementary: bool = False,
                  typed: Mapping[Path, str] | None = None) -> Document:  # fmt: skip
    """The main text's document, or the supplement's, read from the manuscript folder. `typed`
    gives the text of a file as it is in the editor, which is read in place of the file's."""
    from manuscript_guard.contracts._schema import Unreadable, read_text
    from manuscript_guard.gates.numbers import is_supplementary, source_files

    def gathered(glob: str) -> tuple[dict[str, str], frozenset[str]]:
        found, failed = {}, set()
        for path in source_files(manuscript_dir, glob=glob):
            if is_supplementary(manuscript_dir, path) != supplementary:
                continue
            name = path.relative_to(manuscript_dir).as_posix()
            if typed is not None and path in typed:
                found[name] = typed[path]
                continue
            try:
                found[name] = read_text(path)
            except Unreadable:
                failed.add(name)
        return found, frozenset(failed)

    files, unreadable = gathered("*.tex")
    packages, _ = gathered("*.sty")
    classes, _ = gathered("*.cls")
    entry = SUPPLEMENT_ENTRY if supplementary else ENTRY
    return read_tree(files, entry, packages=packages, unreadable=unreadable, classes=classes)


# ------------------------------------------------------------ where TeX stops reading a file

#: An environment that writes what it holds to a file, in which `%` is no comment and an
#: `\endinput` ends the file written, not the file it stands in.
FILECONTENTS = re.compile(r"\\begin\s*\{filecontents\*?\}.*?\\end\s*\{filecontents\*?\}",
                          re.DOTALL)  # fmt: skip
#: Where TeX stops reading a file, at the end of the line it stands on.
_ENDINPUT = re.compile(r"\\endinput(?![A-Za-z@])")
#: An environment whose content TeX reads as characters, where `\endinput` is text.
_RAW_ENVIRONMENT = re.compile(r"\\begin\s*\{(?P<name>verbatim\*?|Verbatim|lstlisting|comment)\}"
                              r".*?\\end\s*\{(?P=name)\}", re.DOTALL)  # fmt: skip


def as_text(source: Source, *, written_out: bool = True) -> list[tuple[int, int]]:
    """Where TeX reads no command of `source`: a comment, what it never prints, a `\\verb`, a
    listing, and, with `written_out`, a file `filecontents` writes. Not a `\\texttt`, which
    the reader's code spans hold too and where TeX runs commands (round 3 of step 10)."""
    reading, text = source.reading, source.text
    verbs = [(start, end) for start, end in reading.code
             if re.search(r"\\verb\*?$", text[max(0, start - 6) : start])]  # fmt: skip
    files = [found.span() for found in FILECONTENTS.finditer(text)] if written_out else []
    return [*reading.comments, *reading.unprinted, *verbs, *files,
            *(found.span() for found in _RAW_ENVIRONMENT.finditer(text))]


def endinput(source: Source) -> tuple[int, int, int] | None:
    """The `\\endinput` TeX stops reading `source` at, as its start, its end and the end of
    its line, to which TeX reads on; None where it reads to the end. One in the body, or in
    the whole of a file with no `\\begin{document}`; not in a comment, what TeX never prints,
    a definition's body, a `\\verb`, a listing, a file `filecontents` writes, or a
    conditional the reader skipped, which works out no condition: a file that guards itself
    against a second input (`\\ifdefined\\hlloaded\\endinput\\fi`) is read whole the first
    time. The build's folder writes a file input to that line and a box set apart ends there
    (round 2 of #1083: one a package written in the preamble ends with stopped the main file
    there, and the box reader and the folder read a guarded file each its own way)."""
    reading, text = source.reading, source.text
    first = max(reading.body_start, 0)
    last = reading.body_end if reading.body_end >= 0 else len(text)
    passed = [*as_text(source), *reading.bodies,
              *((block.offset, block.end) for block in reading.skipped
                if block.kind == "conditional")]  # fmt: skip
    for found in _ENDINPUT.finditer(text, first, last):
        if not any(low <= found.start() < high for low, high in passed):
            line_end = text.find("\n", found.end())
            return found.start(), found.end(), len(text) if line_end < 0 else line_end
    return None
