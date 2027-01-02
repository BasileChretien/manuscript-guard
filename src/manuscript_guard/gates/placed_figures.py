"""The figure files a paper places the ordinary way, not through a binding.

Most papers place a figure as LaTeX's `\\includegraphics{...}` or Markdown's `![...](path)`,
and a paper brought in from Word (`init --from`) places each picture as an image in
`manuscript/media/`. Figure review (G10), alternative text and the colour-vision check (G3)
read every figure the paper places, these with those an analysis emits and the manuscript
binds (`{{figure.key}}`, `\\mg{figure.key}`). A placed file is known by its path from the
project's root, `manuscript/figs/fig1.pdf`, and its records stand beside it as an emitted
figure's stand beside it in `figures/`: its review in `fig1.review.yaml`, its alternative
text in `fig1.guard.yaml` under `alt:`.

Found as the build finds them:

* LaTeX: each `\\includegraphics` of the main text's and the supplement's documents, outside
  what TeX never prints, from its entry file's folder, then each folder `\\graphicspath`
  names, and a file the import package imported from its folder as well; a name with no
  extension, or one graphicx does not know, with each extension pdfTeX's graphicx tries, in
  its order (`EXTENSIONS`), the extension outermost, as graphicx loops.
* Markdown: each image outside code, comments and the front matter, its path from the
  project's root, which pandoc runs from. A web address is no file of the paper's, and a
  reference image, `![a][b]`, is not read.

A picture named on another computer fails and is not looked for (`figure-on-another-computer`):
on Windows looking alone signs in there (`other_computers.py`).

A path that names no file is passed over: the build says so. A file written or linked
outside the project, by a path from the root of the disk, one that climbs out with "..", or
through a link, is checked where it is, named by its file name alone, so that no folder of
the author's is written into what is submitted, and named in a note
(`figure-outside-project`). A picture in a definition's body
places nothing, even where the command is used (Known gaps).
A file in `figures/` of a figure an analysis emits is that figure, read as it always was.

What a placed figure draws is not traced to the results (G3's number checks read what the
analysis renders in `figures/`): `figure-untraced`, one note that names each such figure.
"""

from __future__ import annotations

import os
import posixpath
import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.contracts._schema import ContractError
from manuscript_guard.contracts.project import Project
from manuscript_guard.findings import INFO, Finding, Report
from manuscript_guard.other_computers import decoded, other_computer, picture_elsewhere
from manuscript_guard.said import say

GATE = "G3"
#: The extensions pdfTeX's graphicx tries, in its order, for a picture named without one, as
#: the submission folder resolves them (`build/latex_pack.py`).
EXTENSIONS = (".pdf", ".png", ".jpg", ".mps", ".jpeg", ".jbig2", ".jb2", ".PDF", ".PNG",
              ".JPG", ".JPEG", ".JBIG2", ".JB2", ".eps")  # fmt: skip
#: `\\graphicspath{{a/}{b/}}`, its list of folders.
_GRAPHICSPATH = re.compile(r"\\graphicspath\s*\{\s*((?:\{[^{}]*\}\s*)*)\}")
_FOLDER = re.compile(r"\{([^{}]*)\}")
#: The commands that place a picture and that name folders of pictures, to before what they take.
_PLACES = re.compile(r"\\includegraphics(?![A-Za-z@])\s*\*?\s*")
_FOLDERS = re.compile(r"\\graphicspath(?![A-Za-z@])\s*")
_SPACE = re.compile(r"\s*")
#: What opens or closes an argument, and an escaped character, which does neither.
_BRACKET = re.compile(r"\\.|[\[\]{}]", re.DOTALL)
#: A LaTeX comment, an unescaped `%` to its line's end.
_COMMENT = re.compile(r"(?<!\\)((?:\\\\)*)%[^\n]*")
#: A Markdown image, `![description](path "title"){attributes}`: its path in angle brackets,
#: or bare, where it may hold a pair of parentheses, `f(1).png`, as pandoc reads one.
_IMAGE = re.compile(
    r"!\[(?P<described>(?:[^\[\]\\]|\\.|\[[^\[\]]*\])*)\]\(\s*(?:<(?P<angled>[^<>\n]+)>"
    r"|(?P<bare>(?:[^\s()\\]|\\.|\([^\s()]*\))+))"
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^)]*\)))?\s*\)"
)
#: A backslash escape in a bare path, which pandoc reads as the character after it.
_ESCAPED = re.compile(r"\\([!-/:-@\[-`{-~])")
#: A web address: a scheme of two letters or more, so that a drive, `C:/`, is a path.
_WEB = re.compile(r"^(?:[A-Za-z][A-Za-z0-9+.-]+:|//|#)")


@dataclass(frozen=True)
class Placed:
    """One figure file the paper places, not by a binding."""

    #: The file, as found: through a link where the manuscript reaches it through one.
    path: Path
    #: Its path from the project's root, `/` between folders: what it is known by.
    name: str
    #: Whether only the supplement places it.
    supplementary: bool
    #: Whether the file is outside the project, where a link leads (`figure-outside-project`).
    outside: bool = False

    @property
    def sidecar(self) -> Path:
        """Where its alternative text and print width are written, beside it."""
        return self.path.with_name(f"{self.path.stem}.guard.yaml")


def placed_files(project: Project) -> list[Placed]:
    """Each figure file the manuscript places by `\\includegraphics` or as a Markdown image,
    once, one per figure where it places a figure's exports in two formats, a figure an
    analysis emits and the manuscript binds left out."""
    from manuscript_guard.gates.figure_review import REVIEWABLE, choose

    manuscript = project.path("manuscript")
    if not manuscript.is_dir():
        return []
    root = project.root.absolute()
    real_root = _resolved(root) or root
    named, emitted, _elsewhere = _read(project, manuscript)
    figures = _resolved(project.path("figures"))
    # Found again on each call, outside what `_read` keeps: a file saved since the last call
    # is the one graphicx finds now (the fix-only round of #630).
    found_in = [(path, supplementary) for path, supplementary in
                (_found(project, manuscript, one) for one in named) if path is not None]
    # By the file a path leads to, the first path that leads there kept: the one the records
    # stand beside, through a link where it goes through one.
    seen: dict[Path, tuple[Path, bool]] = {}
    for written, supplementary in found_in:
        path = Path(os.path.normpath(written))
        found = _resolved(path)
        if found is None or not found.is_file() or found.suffix.lower() not in REVIEWABLE:
            continue
        if found.parent == figures and found.stem in emitted:
            continue
        first, only = seen.get(found, (path, True))
        seen[found] = (first, only and supplementary)
    links = dict(seen.values())
    return [Placed(path, _named(path, root),
                   all(only for other, only in links.items()
                       if (other.parent, other.stem) == (path.parent, path.stem)),
                   outside=not _inside(path, real_root))
            for path in choose(list(links))]  # fmt: skip


def pictures_placed(project: Project) -> dict[str, Path]:
    """Every picture file the manuscript places the ordinary way, by the name `placed_files`
    gives it: of any kind, and each format of a figure it places in two. What the documents hold,
    for `gates/pack.py`; what a reader is asked to look at is `placed_files`."""
    manuscript = project.path("manuscript")
    if not manuscript.is_dir():
        return {}
    root = project.root.absolute()
    named, _emitted, _elsewhere = _read(project, manuscript)
    found = (_found(project, manuscript, one)[0] for one in named)
    paths = [Path(os.path.normpath(path)) for path in found if path is not None]
    return {_named(path, root): path for path in paths if path.is_file()}


#: What a manuscript names as a picture: a Markdown image's path from the project's root and
#: whether the supplement holds it, or an `\\includegraphics`'s path as written with whether
#: the supplement's document holds it, its entry file, the folder its file was imported from
#: and the document's `\\graphicspath` folders.
Named = tuple[str, bool] | tuple[str, bool, str, str, tuple[str, ...]]
#: A picture, or a folder of pictures, named on another computer: the file that names it, the
#: line, and the name as written.
Elsewhere = tuple[Path, int, str]
#: What `_read` read, by what it read: `check` asks for the placed figures from four gates,
#: and reading the LaTeX documents and the bindings each time took a sixth of its time on a
#: twin of thirty pictures (round 1 of #630). Kept for the last few manuscripts: what they
#: name, not the files that names, which are found on each call.
_Read = tuple[tuple[Named, ...], frozenset[str], tuple[Elsewhere, ...]]
_CACHE: dict[tuple[str, str], _Read] = {}
_CACHE_SIZE = 4
#: The suffixes of the files what the manuscript places is read from.
_SOURCES = {".md", ".tex", ".sty", ".cls"}


def _read(project: Project, manuscript: Path) -> _Read:
    """Each picture the manuscript names, as it names it, the names of the figures it binds,
    and each picture it names on another computer; read once for each content of its sources,
    so a changed file is read again."""
    from manuscript_guard.gates.figure_files import _placed
    from manuscript_guard.text.reader import LATEX, manuscript_format

    key = (f"{project.root.absolute()}|{manuscript.absolute()}", _sources_digest(manuscript))
    if key in _CACHE:
        return _CACHE[key]
    latex = manuscript_format(manuscript) == LATEX
    named = tuple(latex_included(manuscript) if latex else _markdown(manuscript))
    elsewhere = tuple(_latex_elsewhere(manuscript, project.root) if latex
                      else _markdown_elsewhere(manuscript, project.root))  # fmt: skip
    try:
        emitted = frozenset(name for name, _supplementary in _placed(project))
    except (ContractError, OSError):
        emitted = frozenset()  # a file that cannot be read is named by the check that reads it
    while len(_CACHE) >= _CACHE_SIZE:
        _CACHE.pop(next(iter(_CACHE)))
    _CACHE[key] = (named, emitted, elsewhere)
    return _CACHE[key]


def _found(project: Project, manuscript: Path, named: Named) -> tuple[Path | None, bool]:
    """The file a picture the manuscript names is, as the build finds it, or None."""
    if len(named) == 2:
        away = other_computer(named[0], project.root)
        return None if away else project.root / named[0], named[1]
    written, supplementary, entry, imported, folders = named
    return resolve_graphic(manuscript, entry, imported, list(folders), written), supplementary


def _sources_digest(manuscript: Path) -> str:
    """A digest of every source file's path and bytes under `manuscript`."""
    import hashlib

    digest = hashlib.sha256()
    for path in sorted(manuscript.rglob("*")):
        if path.suffix.lower() in _SOURCES and path.is_file():
            try:
                data = path.read_bytes()
            except OSError:
                data = b"\x00unreadable"
            digest.update(path.relative_to(manuscript).as_posix().encode("utf-8") + b"\x00")
            digest.update(hashlib.sha256(data).digest())
    return digest.hexdigest()


def _resolved(path: Path) -> Path | None:
    try:
        return path.resolve()
    except (OSError, RuntimeError, ValueError):
        return None


def _from_root(path: Path, root: Path) -> str | None:
    """`path` from the project's root, as written through any link, `/` between folders; None
    for a path written outside the project."""
    try:
        named = Path(os.path.relpath(path, root)).as_posix()
    except ValueError:  # another drive
        return None
    return None if named == ".." or named.startswith("../") else named


def _named(path: Path, root: Path) -> str:
    """`path` from the project's root; a path written outside the project by its file name
    alone, which names none of the author's folders."""
    return _from_root(path, root) or path.name


def _inside(path: Path, real_root: Path) -> bool:
    found = _resolved(path)
    return found is not None and found.is_relative_to(real_root)


def _markdown(manuscript: Path) -> list[tuple[str, bool]]:
    """Each Markdown image's path, from the project's root, and whether the supplement holds
    it."""
    from manuscript_guard.contracts._schema import read_text
    from manuscript_guard.gates.numbers import is_supplementary, source_files

    found = []
    for path in source_files(manuscript):
        try:
            text = read_text(path)
        except (ContractError, OSError):
            continue  # a file that cannot be read is named by the check that reads it
        supplementary = is_supplementary(manuscript, path)
        found += [(target, supplementary) for target in images(text)]
    return found


def _markdown_elsewhere(manuscript: Path, root: Path) -> Iterator[Elsewhere]:
    """Each Markdown image named on another computer than the paper at `root`."""
    from manuscript_guard.contracts._schema import read_text
    from manuscript_guard.gates.numbers import source_files

    for path in source_files(manuscript):
        try:
            text = read_text(path)
        except (ContractError, OSError):
            continue
        for start, target, _web in _targets(text):
            if picture_elsewhere(target, root):
                yield path, text.count("\n", 0, start) + 1, target


@dataclass(frozen=True)
class Image:
    """An image a Markdown text places: where it runs, its path as `images` gives it, and its
    description, which pandoc prints as its caption."""

    start: int
    end: int
    target: str
    described: str


def images_in(text: str) -> list[Image]:
    """The images of `images`, each with where it stands."""
    return [Image(one.start(), one.end(), decoded(target), text[slice(*one.span("described"))])
            for one, target, web in _matched(text) if not web]  # fmt: skip


def images(text: str) -> list[str]:
    """The path of each image a Markdown text places, outside code, comments and the front
    matter, as written, with its percent escapes read where they are written; a web address
    left out."""
    return [decoded(target) for _start, target, web in _targets(text) if not web]


def _targets(text: str) -> list[tuple[int, str, bool]]:
    """Where each image a Markdown text places stands, its address with its percent escapes
    as written, and whether that is a web address."""
    return [(match.start(), target, web) for match, target, web in _matched(text)]


def _matched(text: str) -> list[tuple[re.Match[str], str, bool]]:
    """What `_targets` says, with the whole of each image in place of where it begins."""
    from manuscript_guard.text.masking import (
        _code_spans,
        blank,
        fenced_blocks,
        front_matter_end,
        html_comments,
    )

    fences = fenced_blocks(text)
    spans = [(fence.start, fence.end) for fence in fences]
    spans += [(0, front_matter_end(text)), *html_comments(text, fences), *_code_spans(text)]
    found = []
    for match in _IMAGE.finditer(blank(text, spans)):
        target = (match["angled"] or match["bare"]).strip()
        if target:
            named = _ESCAPED.sub(r"\1", target) if match["bare"] else target
            found.append((match, named, bool(_WEB.match(target))))
    return found


def latex_graphics(manuscript: Path) -> list[tuple[Path, bool]]:
    """Each `\\includegraphics`'s file in the main text's document and in the supplement's,
    and whether it is the supplement's."""
    found = []
    for written, supplementary, entry, imported, folders in latex_included(manuscript):
        hit = resolve_graphic(manuscript, entry, imported, list(folders), written)
        if hit is not None:
            found.append((hit, supplementary))
    return found


def latex_included(manuscript: Path) -> list[tuple[str, bool, str, str, tuple[str, ...]]]:
    """Each `\\includegraphics` of the main text's document and of the supplement's, as
    written, with whether it is the supplement's, its entry file, the folder its file was
    imported from and the document's `\\graphicspath` folders: what finds its file."""
    from manuscript_guard.text.latex.structure import ENTRY, SUPPLEMENT_ENTRY, read_document

    found = []
    for supplementary in (False, True):
        entry = SUPPLEMENT_ENTRY if supplementary else ENTRY
        try:
            document = read_document(manuscript, supplementary=supplementary)
        except (ContractError, OSError):
            continue
        tree = [source for source in document.sources if not source.loose]
        folders = tuple(graphics_folders(source.text for source in tree))
        found += [(written, supplementary, entry, source.imported, folders)
                  for source in tree for written in included(source)]  # fmt: skip
    return found


def _latex_elsewhere(manuscript: Path, root: Path) -> Iterator[Elsewhere]:
    """Each `\\includegraphics`, and each folder of a `\\graphicspath`, named on another
    computer than the paper at `root`. One that begins with two backslashes TeX reads as
    commands, and is no path."""
    from manuscript_guard.text.latex.structure import read_document

    seen = set()
    for supplementary in (False, True):
        try:
            document = read_document(manuscript, supplementary=supplementary)
        except (ContractError, OSError):
            continue
        for source in document.sources:
            if source.loose or source.path in seen:
                continue
            seen.add(source.path)
            named = [*_included_at(source), *folders_named(source.text)]
            for start, written in sorted(named):
                if other_computer(written, root):
                    line = source.text.count("\n", 0, start) + 1
                    yield manuscript / source.path, line, written


def graphics_folders(texts) -> list[str]:
    """The folders the `\\graphicspath` of each text names, in order, comments left out."""
    return list(dict.fromkeys(
        one[1].strip() for text in texts for match in _GRAPHICSPATH.finditer(_shown(text))
        for one in _FOLDER.finditer(match[1]) if one[1].strip()))  # fmt: skip


def _shown(text: str) -> str:
    """A LaTeX text with its comments blanked, not taken out: what follows one stays where it
    is."""
    return _COMMENT.sub(lambda found: found[1] + " " * (len(found[0]) - len(found[1])), text)


def pictures_named(text: str) -> list[tuple[int, str]]:
    """Where each `\\includegraphics` of a LaTeX text stands, and its path as written, by its form
    alone: for a text the reader may stop in before its end, a journal's template among it."""
    text = _shown(text)
    closed = _closings(text)
    named = []
    for found in _PLACES.finditer(text):
        at = found.end()
        while text[at : at + 1] == "[" and at in closed:
            at = _SPACE.match(text, closed[at] + 1).end()
        if text[at : at + 1] == "{" and at in closed:
            named.append((found.start(), text[at + 1 : closed[at]].strip()))
    return named


def folders_named(text: str) -> list[tuple[int, str]]:
    """Where each folder a `\\graphicspath` of a LaTeX text names stands, and its name as
    written, by its form alone: one in braces of its own too, which `graphics_folders` passes
    over."""
    text = _shown(text)
    closed = _closings(text)
    named = []
    for found in _FOLDERS.finditer(text):
        end = closed.get(found.end(), 0)
        at = text.find("{", found.end() + 1, end)
        while at != -1:
            past = closed.get(at, at)  # an escaped brace opens nothing
            if past > at:
                named.append((at, text[at + 1 : past].strip()))
            at = text.find("{", past + 1, end)
    return named


def _closings(text: str) -> dict[int, int]:
    """Where what each `{` and each `[` of a LaTeX text opens is closed, as TeX reads what a
    command takes: a brace by the one that balances it, a bracket by the first `]` that no brace
    holds. Read once, from the end, so that a text of openings nothing closes takes no longer."""
    closed: dict[int, int] = {}
    braces: list[int] = []
    # The next `]` in each group open here, the innermost last.
    nearest: list[int | None] = [None]
    for found in reversed(list(_BRACKET.finditer(text))):
        sign, at = found[0], found.start()
        if sign == "}":
            braces.append(at)
            nearest.append(None)
        elif sign == "{" and braces:
            closed[at] = braces.pop()
            nearest.pop()
        elif sign == "]":
            nearest[-1] = at
        elif sign == "[" and nearest[-1] is not None:
            closed[at] = nearest[-1]
    return closed


def included(source) -> list[str]:
    """The path each `\\includegraphics` of a LaTeX file names, where TeX prints it, as
    written: not in what TeX never prints, nor in a definition's body, which prints only
    where the command is used (round 1 of #630); one built by a command or a parameter,
    `#1`, is no path."""
    return [written for _start, written in _included_at(source) if not set(written) & set("{}")]


def _included_at(source) -> list[tuple[int, str]]:
    """Where each picture `included` gives stands, and its path; and each whose path is in braces
    of its own, `{flow.chart}.png`, which `included` passes over."""
    reading = source.reading
    out = []
    for start, end, opened in reading.graphics:
        if any(begin <= start < finish for begin, finish in (*reading.unprinted,
                                                             *reading.bodies)):  # fmt: skip
            continue
        written = source.text[opened + 1 : end - 1].strip().strip('"').strip()
        # Nor is one a comment stands in, which TeX takes out: BUILD says where that is elsewhere.
        if written and not set(written) & set("#\\%"):
            out.append((start, written))
    return out


def resolve_graphic(
    manuscript: Path, entry: str, imported: str, folders: list[str], written: str
) -> Path | None:
    """The file an `\\includegraphics{written}` places, as graphicx finds it: each extension
    in turn, and for each, the entry file's folder, the folder an imported file came from,
    then each folder of `\\graphicspath`. None where none is a file."""
    base = posixpath.dirname(entry)
    places = [base, *([posixpath.join(base, imported)] if imported else [])]
    # One on another computer is said by `_latex_elsewhere`; in quotes, it would be one here.
    places += [posixpath.join(base, folder) for folder in folders
               if not other_computer(folder, manuscript)]  # fmt: skip
    names = [written] if posixpath.splitext(written)[1] in EXTENSIONS else []
    names += [written + extension for extension in EXTENSIONS]
    for name in names:
        for place in places:
            named = posixpath.normpath(posixpath.join(place, name))
            if other_computer(named, manuscript):
                continue  # `figure-on-another-computer`, and never looked for
            candidate = manuscript / named
            if candidate.is_file():
                return candidate
    return None


def check_placed(project: Project) -> Report:
    """One note naming each placed figure outside `figures/`, whose numbers are not traced
    to the results, one naming each the manuscript reaches outside the project, through
    a link, and a failure for each named on another computer."""
    from manuscript_guard.gates.figure_review import under

    figures = project.path("figures")
    placed = placed_files(project)
    untraced = [found for found in placed if not under(found.path, figures)]
    outside = [found for found in placed if found.outside]
    findings = ([_untraced(untraced)] if untraced else []) + (
        [_outside(outside)] if outside else [])  # fmt: skip
    findings += [_away(*one) for one in pictures_elsewhere(project)]
    return Report(tuple(findings))


def pictures_elsewhere(project: Project) -> tuple[Elsewhere, ...]:
    """Each picture, or folder of pictures, that `check_placed` fails as on another computer."""
    manuscript = project.path("manuscript")
    return _read(project, manuscript)[2] if manuscript.is_dir() else ()


def _away(path: Path, line: int, named: str) -> Finding:
    return Finding(
        gate=GATE,
        code="figure-on-another-computer",
        message=say(
            "a picture is named on another computer ({named}), and is not looked for", named=named
        ),
        path=path,
        line=line,
        hint="on Windows just looking for it signs you in to that computer; copy the picture into "
        "the project, beside the manuscript, and name it there. The address of a web page is "
        "written whole, with its https:",
    )


def _outside(outside: list[Placed]) -> Finding:
    names = [found.name for found in outside]
    return Finding(
        gate=GATE,
        code="figure-outside-project",
        severity=INFO,
        message=say(
            "{count} placed figure(s) are written or linked outside the project: "
            "{names}. Each is reviewed, described and read where it is, and its review and guard "
            "file are kept there, out of the project's history",
            count=len(outside),
            names=names,
        ),
        path=outside[0].path,
        hint="copy the file into the project, beside the manuscript, so that the paper's "
        "repository holds what it prints and the records of it",
    )


def _untraced(untraced: list[Placed]) -> Finding:
    names = [placed.name for placed in untraced]
    return Finding(
        gate=GATE,
        code="figure-untraced",
        severity=INFO,
        message=say(
            "the numbers drawn in {count} placed figure(s) are not traced to the "
            "results, since no analysis emits them: {names}",
            count=len(untraced),
            names=names,
        ),
        path=untraced[0].path,
        hint="render a figure from a script that reads the results, into figures/, and place "
        "it by binding, \\mg{figure.key} or {{figure.key}}: G3 then reads what it draws. Its "
        "review, alternative text and colours are checked either way",
    )
