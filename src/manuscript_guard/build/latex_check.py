"""BUILD for a LaTeX manuscript: what the reader refused, and the files nothing inputs.

Each refusal of the LaTeX reader is a finding at its file and line: a group, an environment,
maths, a `\\verb` or an `\\iffalse` left open (`tex-unbalanced`), and what the reader does not
read exactly, an `\\input` it cannot follow among them (`tex-refused`). Both fail at every
stage: past a refusal of the reader nothing more of the file is read, so no gate checks what
it prints there; past one the tree makes, an `\\input` it cannot follow or an encoding, the
file is read on, and so it is past a block the reader skips, a `\\makeatletter` in the body to
its `\\makeatother` or a conditional to its `\\fi`, of which no gate reads anything. A `.tex`
file that no `\\input` the reader follows names is a warning (`tex-not-input`): it is read as
loose body under no heading. That is a file nothing inputs, one input from inside a
definition or a hook, which LaTeX may still print, and one whose path a command builds,
`\\input{\\dir/methods}`, which the reader cannot read exactly. One input by a path written
out in full past where the reader stopped in a file, there or through a file input there,
is named once in that refusal's finding instead, which fails already, and so is one input
inside a block the reader skipped, by `\\input{...}` or `\\include{...}`, in that block's
(`past_stops`, `inside_blocks`, the rules `audit` says each is not followed by; Basile,
2026-11-21, "Fold the warnings": a paper refused at its preamble had 17 files warned of as
named by no `\\input`, 15 of them judged false). Warned of as before are one that a file
reached past a stop inputs past that file's own stop, one a block inputs without braces or
by `\\import` or `\\subimport`, and one that a file input only inside a block inputs in
turn. A `.tex` file that holds
a document of its own, its own `\\begin{document}`, beside a document's entry file is
another document, which is never read as part of that one (`tex-second-document`): it fails
at every stage, as a file of the other format does, since no gate reads it and no build
prints it. A file a class or a package inputs is neither: it is the class's. A Markdown
manuscript has none of these.

A file named on another computer, `//computer/share/a`, fails at every stage too
(`tex-file-on-another-computer`), whatever the command that takes it, in each file of the
manuscript TeX could read (`text/latex/elsewhere.py`), and in `references.bib`, whose entries
BibTeX copies into one it does: on Windows opening it signs in there
(`other_computers.py`). One that a refusal above names already, or that G3 says of a picture
(`figure-on-another-computer`), is said once. The build asks the same before it starts TeX.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import NamedTuple

from manuscript_guard import keys
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.other_computers import other_computer
from manuscript_guard.said import ours, say
from manuscript_guard.text.latex.elsewhere import files_named
from manuscript_guard.text.latex.mask import Refusal
from manuscript_guard.text.latex.structure import (
    ENTRY,
    SECOND_DOCUMENT,
    SUPPLEMENT_ENTRY,
    Document,
    inside_blocks,
    past_stops,
    read_document,
)
from manuscript_guard.text.reader import LATEX, manuscript_format

GATE = "BUILD"
_HINTS = {
    "tex-unbalanced": "close it where it should close, or take out what closes nothing",
    "tex-refused": "write it so that it can be read, or take it out; the rest of the file is "
    "not read until then",
    SECOND_DOCUMENT: say("if it is the supplement, make it manuscript/{entry}; if it is not, "
                         "move it out of manuscript/ or into a folder whose name starts with '_'",
                         entry=SUPPLEMENT_ENTRY),
}
#: A refusal the tree makes, an input it cannot follow or an encoding, past which the file
#: is still read (round 1 of #637: the hint said it was not).
_TREE_HINT = "write it so that it can be read, or take it out; the rest of the file is read"
#: A block the reader skipped to its end, and read on past (Basile, 2026-11-13).
_SKIPPED_HINT = ("move it to the preamble, or take it out; nothing in it is read, and the rest "
                 "of the file is")  # fmt: skip
#: The files of a manuscript that are LaTeX, by their suffix. In one of another kind that TeX may
#: be told to read, a script or a list of references, a name counts only where a command takes it:
#: an entry's `file = {//computer/a.pdf}` is a note of its owner's, which nothing opens.
_TEX_FILES = frozenset({".tex", ".ltx", ".sty", ".cls", ".clo", ".def", ".cfg", ".fd", ".ldf",
                        ".bbx", ".cbx", ".lbx", ".tikz", ".pgf", ".bbl"})  # fmt: skip
#: What TeX and BibTeX say of a run, which quotes the paper as it was and which neither reads.
_SAID_OF_A_RUN = frozenset({".log", ".blg"})


def _hint(refusal, *, stopped: bool) -> str | None:
    """What to do about a refusal: `stopped` where the reader stopped at it, and not only the
    tree it is one of."""
    if refusal.end >= 0:
        return _SKIPPED_HINT
    if refusal.code == "tex-refused" and not stopped:
        return _TREE_HINT
    if refusal.code in _HINTS:
        return _HINTS[refusal.code]
    return None


def check_latex(project) -> Report:
    """Every refusal of the reader, in the main text's document and the supplement's, and
    every file of either that nothing inputs."""
    folder = project.path("manuscript")
    if manuscript_format(folder) != LATEX:
        return Report()
    findings: list[Finding] = []
    refused: set[tuple[Path, int]] = set()
    has_supplement = any((folder / "supplementary").rglob("*.tex"))
    for supplementary in (False, True) if has_supplement else (False,):
        document = read_document(folder, supplementary=supplementary)
        entry = SUPPLEMENT_ENTRY if supplementary else ENTRY
        named = _named(document, entry)
        refused |= {(folder / path, refusal.offset) for path, refusal in document.refusals}
        findings += refusals_said(document, folder, supplementary=supplementary, named=named)
        folded = {target for targets in named.values() for target in targets}
        for path in document.loose:
            if path in folded:
                continue
            findings.append(
                Finding(
                    gate=GATE,
                    code="tex-not-input",
                    severity=WARN,
                    message=say("manuscript/{path} is named by no \\input the reader follows: "
                                "it is read as body under no heading", path=path),
                    path=folder / path,
                    hint=say("\\input it where it belongs from {entry}, outside a definition "
                             "and before any refusal, or move it into a folder whose name "
                             "starts with '_'", entry=entry),
                )
            )
    findings += _elsewhere(project, folder, refused)
    return Report(tuple(findings))


def refusals_said(
    document: Document, folder: Path, *, supplementary: bool,
    named: dict[tuple[str, Refusal], list[str]] | None = None,
) -> list[Finding]:  # fmt: skip
    """A finding for each refusal in the document read from the manuscript folder `folder`,
    the main text's or the supplement's. The language server says those of the file that is
    typed in, whose text is not on the disk yet: so each is placed in the text the document was
    read from."""
    if named is None:
        named = _named(document, SUPPLEMENT_ENTRY if supplementary else ENTRY)
    texts = {source.path: source.text for source in document.sources}
    stops = {(source.path, refusal) for source in document.sources
             for refusal in source.reading.refusals}  # fmt: skip
    found = []
    for path, refusal in document.refusals:
        # A document of its own is no source of this one, but is a file it was read from.
        text = texts[path] if path in texts else document.files[path]
        found.append(
            Finding(
                gate=GATE,
                code=refusal.code,
                message=_said(path, refusal, named.get((path, refusal), [])),
                path=folder / path,
                line=text.count("\n", 0, refusal.offset) + 1,
                **_keyed(path, text, refusal, supplementary),
                # One the tree makes, an input it cannot follow, leaves the file read.
                hint=_hint(refusal, stopped=(path, refusal) in stops),
            )
        )
    return found


class Elsewhere(NamedTuple):
    """A file named on another computer: the file that names it, the line, where the command that
    takes it stands, and the name as written."""

    path: Path
    line: int
    command: int
    named: str


def files_elsewhere(folder: Path, root: Path, *more: Path) -> Iterator[Elsewhere]:
    """Each file that the files under `folder`, and `more`, name on another computer than the
    paper at `root`, for TeX to open; a folder set aside, whose name starts with `_`, passed over
    as `check` passes it over."""
    from manuscript_guard.gates.numbers import source_files

    for path in (*source_files(folder, glob="*"), *more):
        kind = path.suffix.lower()
        if kind in _SAID_OF_A_RUN or not path.is_file():
            continue
        text = _read(path, latex=kind in _TEX_FILES)
        # A `%` opens no comment for BibTeX, which copies it: a percentage is one, in a title.
        for command, at, named in files_named(text.replace("%", " ") if kind == ".bib" else text):
            if (kind in _TEX_FILES or text[command] == "\\") and other_computer(named, root):
                yield Elsewhere(path, text.count("\n", 0, at) + 1, command, named)


def _read(path: Path, *, latex: bool) -> str:
    """A file's text, at the offsets the reader gives (`read_text`). One that is not UTF-8, which
    the check that reads it says, is read all the same: its slashes are the same in any encoding.
    Of a file that is not `latex`, none where it holds no command, or is a picture: one holds a
    NUL, or begins as PostScript does, whose drawing can be millions of characters."""
    try:
        data = path.read_bytes()
    except OSError:
        return ""  # one that cannot be opened, TeX cannot open either
    if not latex and (b"\\" not in data or b"\0" in data or data.startswith(b"%!PS")):
        return ""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _elsewhere(project, folder: Path, refused: set[tuple[Path, int]]) -> Iterator[Finding]:
    """A failure for each file named on another computer, but for one the command at a place in
    `refused` names, which fails there, and a picture that G3 says is there."""
    from manuscript_guard.gates.placed_figures import pictures_elsewhere

    pictures = pictures_elsewhere(project)
    references = project.path("literature") / "references.bib"
    for path, line, command, named in files_elsewhere(folder, project.root, references):
        if (path, command) in refused or any(
                (path, line) == (at, on) and _bare(named) in _bare(picture)
                for at, on, picture in pictures):  # fmt: skip
            continue
        yield Finding(
            gate=GATE,
            code="tex-file-on-another-computer",
            message=say("a file is named on another computer ({named}), where TeX would open it",
                        named=named),
            path=path,
            line=line,
            hint="on Windows opening it signs you in to that computer; copy the file into the "
            "project, beside the manuscript, and name it there. Where the text only says where a "
            "file is, write its name in \\texttt{}",
        )  # fmt: skip


def _bare(named: str) -> str:
    """A file's name with no quote and no brace, which each reader keeps in its own way."""
    return named.translate(str.maketrans("", "", '"{}'))


def _keyed(path: str, text: str, refusal: Refusal, supplementary: bool) -> dict:
    """What a `tex-refused` finding's key is made of (`keys`): its subject, the file as the
    project names it with the refusal's kind, `manuscript/main.tex@encoding`, never its
    message, which is reworded; and the line it stands on as its sentence, so that two of one
    kind in one file are two keys, numbered where they stand on one line. The other codes
    keep the key of their context."""
    if refusal.code != "tex-refused":
        return {}
    start = text.rfind("\n", 0, refusal.offset) + 1
    end = text.find("\n", refusal.offset)
    line = text[start : end if end >= 0 else len(text)]
    part = keys.SUPPLEMENT if supplementary else keys.MAIN
    return {"subject": f"manuscript/{path}@{refusal.kind or refusal.code}",
            "sentence": keys.digest(part, line), "at": refusal.offset}  # fmt: skip


def _named(document, entry: str) -> dict[tuple[str, Refusal], list[str]]:
    """Each refusal a file stopped at, or a block it skipped, with its path, and the files
    read as loose body that the inputs past it reach, or inside it name, which its finding
    names rather than each being warned of; resolved among every `.tex` file the document
    was read from, as `audit` resolves them among the folder's."""
    loose = set(document.loose)
    named: dict[tuple[str, Refusal], list[str]] = {}
    for target, stop in past_stops(document, document.files, entry).items():
        if target in loose:
            named.setdefault(stop, []).append(target)
    for target, blocks in inside_blocks(document, document.files, entry).items():
        for block in blocks if target in loose else ():
            if target not in named.setdefault(block, []):
                named[block].append(target)
    return named


def _said(path: str, refusal: Refusal, targets: list[str]) -> str:
    """A refusal's finding: the file, what the reader says, and what it says of the files
    input past it, or inside the block it skipped, where there are any."""
    if not targets:
        return say("manuscript/{path}: {refusal}", path=path, refusal=ours(refusal.message))
    return say("manuscript/{path}: {refusal}; {inputs}", path=path, refusal=ours(refusal.message),
               inputs=_inputs_said(refusal, targets))


def _inputs_said(refusal: Refusal, targets: list[str]) -> str:
    """What a refusal's finding says of the files input past it, or inside the block it
    skipped, which are read as body under no heading."""
    names = [f"manuscript/{target}" for target in sorted(targets)]
    if refusal.end >= 0:
        return say("the file an input inside it names, {names}, is read as body under no "
                   "heading" if len(targets) == 1 else
                   "the {count} files inputs inside it name, {names}, are read as body under "
                   "no heading", count=len(targets), names=names)  # fmt: skip
    return say("the file its inputs past it reach, {names}, is read as body under no heading"
               if len(targets) == 1 else
               "the {count} files its inputs past it reach, {names}, are read as body under no "
               "heading", count=len(targets), names=names)  # fmt: skip
