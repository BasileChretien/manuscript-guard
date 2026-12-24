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
"""

from __future__ import annotations

from manuscript_guard import keys
from manuscript_guard.findings import WARN, Finding, Report
from manuscript_guard.said import ours, say
from manuscript_guard.text.latex.mask import Refusal
from manuscript_guard.text.latex.structure import (
    SECOND_DOCUMENT,
    SUPPLEMENT_ENTRY,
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
    has_supplement = any((folder / "supplementary").rglob("*.tex"))
    for supplementary in (False, True) if has_supplement else (False,):
        document = read_document(folder, supplementary=supplementary)
        texts = {source.path: source.text for source in document.sources}
        stops = {(source.path, refusal) for source in document.sources
                 for refusal in source.reading.refusals}  # fmt: skip
        entry = SUPPLEMENT_ENTRY if supplementary else "main.tex"
        named = _named(document, entry)
        for path, refusal in document.refusals:
            # A document of its own is no source of this one, and is read here for its line.
            text = texts.get(path) or (folder / path).read_text(encoding="utf-8",
                                                                 errors="replace")  # fmt: skip
            findings.append(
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
    return Report(tuple(findings))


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
