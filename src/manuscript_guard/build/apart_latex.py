"""A box the journal takes as a file of its own, set apart from a LaTeX manuscript.

The LaTeX routes of `build/apart.py` (Basile, 2026-12-14). Each box the journal's profile
marks `file: separate` is cut out of what the build compiles, the build's copy in
`build/latex/` and the submission folder's `manuscript.tex`; the author's files are left as
they are. A box goes whole: its environment from `\\begin` to past its `\\end`, or its
heading's command to the next heading of its level or above, as `check` reads it
(`text/boxes.py`). In the build's copy a cut keeps its line breaks, so that an error LaTeX
names is still named at the manuscript's line.

Each box is then a document of its own: the manuscript's preamble, so that its commands
print as they do in the manuscript, and the box, inside the environments it is written in.
A class may print a box only there: Elsevier's `elsarticle` keeps its `highlights` for the
end of the `frontmatter`, and a document of the environment alone has no page. The build
compiles it beside the manuscript and gives it as `build/<id>.pdf`; the submission folder
holds it as `<id>.tex`, its inputs and its values written in, and the pack takes its PDF
beside the manuscript's.

A box set apart holds what its own document can print: no float, picture, table or figure
binding, citation or cross-reference, whose number or reference list is the manuscript's,
no reference list, no command that acts on the whole manuscript (`\\maketitle`,
`\\linenumbers`), which the manuscript would lose, and no environment it opens without
closing or closes without opening. Nor does it hold another box set apart: each goes to a
file of its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from manuscript_guard.build.apart import SetApartError, separate_rules
from manuscript_guard.text.boxes import BoxRule, latex_extents, latex_spans

#: The name the build's copy compiles a box under, beside the manuscript's entry file, which
#: no file of the author's may hold already; its PDF is given as `<id>.pdf`.
COPY_NAME = "{id}-set-apart.tex"
#: A list of references BibTeX, biber or the author prints, which a box may not hold.
_REFERENCE_LIST = re.compile(r"\\(?:bibliography|printbibliography)(?![A-Za-z@])")
#: A command that acts on the whole manuscript: its title, its contents, its lists of tables
#: and figures, its line numbers, its columns, where its front matter, main matter, back
#: matter or appendices begin, its index and its glossaries (rounds 1 and 2 of #1083).
_WHOLE = re.compile(r"\\(?P<name>maketitle|tableofcontents|listoffigures|listoftables|"
                    r"linenumbers|nolinenumbers|onecolumn|twocolumn|frontmatter|mainmatter|"
                    r"backmatter|appendix|printindex|printglossary|printglossaries)"
                    r"(?![A-Za-z@])")  # fmt: skip
#: Where an environment opens or closes.
_ENVIRONMENT = re.compile(r"\\(?P<which>begin|end)\s*\{(?P<name>[^{}]+)\}")


@dataclass(frozen=True)
class Cut:
    """A box cut from a file of the manuscript: the file by its path in the manuscript, where
    the box stands in it, whose box it is, and the environments it stands in, outermost
    first, each by its name and its `\\begin` as written (`_around`)."""

    path: str
    start: int
    end: int
    rule: BoxRule
    around: tuple[tuple[str, str], ...] = ()
    #: The `\\endinput` the box ends on the line of, where it does: the file keeps it, so
    #: that TeX stops there still, and the box's document leaves it out (round 2 of #1083).
    endinput: tuple[int, int] | None = None


def cuts(project, document, *, refuse: bool = True) -> list[Cut]:
    """Each box of the main text's files that the journal takes as a file of its own, in the
    order of the files; `SetApartError` where one holds what its own document cannot print,
    unless `refuse` is false."""
    rules = separate_rules(project)
    if not rules:
        return []
    found: list[Cut] = []
    for source in document.sources:
        if source.loose or source.path.lower().endswith(".sty"):
            continue
        for start, end, rule in latex_extents(source, rules):
            inner = held(source, start, end, rule, rules)
            if inner is not None and refuse:
                raise SetApartError(
                    f"{source.path}: the box {rule.id!r} holds the box {inner.id!r}, and the "
                    "journal takes each as a file of its own (`file: separate` in its "
                    "profile); end the first before the second begins"
                )
            what = refused(source, start, end)
            if what is not None and refuse:
                raise SetApartError(
                    f"{source.path}: the box {rule.id!r} goes to a file of its own (`file: "
                    f"separate` in the journal's profile) and holds {what}, which its own "
                    "document cannot print as the manuscript does; take it out of the box"
                )
            found.append(Cut(source.path, start, end, rule, _around(document, source, start),
                             stopped(source, start, end)))  # fmt: skip
    return found


def stopped(source: Any, start: int, end: int) -> tuple[int, int] | None:
    """The `\\endinput` TeX stops reading the file at, where it stands between `start` and
    `end`."""
    from manuscript_guard.text.latex.structure import endinput

    found = endinput(source)
    return found[:2] if found is not None and start <= found[0] < end else None


def _around(document: Any, source: Any, at: int, depth: int = 0) -> tuple[tuple[str, str], ...]:
    """The environments open at `at` of `source`, outermost first, `document` aside: those
    the `\\input` of the file stands in, where the file that inputs it says, and those the
    file opens itself before `at`. Each by its name and its `\\begin` with the arguments
    written straight after it; one the input stands in is found where it opens."""
    outer: tuple[tuple[str, str], ...] = ()
    parent = next(((one, offset) for one in document.sources if one is not source
                   for offset, target in one.targets if target == source.path), None)  # fmt: skip
    if parent is not None and depth < 64:
        outer = _around(document, parent[0], parent[1], depth + 1)
    elif source.environments:
        outer = tuple((name, f"\\begin{{{name}}}") for name in source.environments)
    start = max(source.reading.body_start, 0)
    printed = _printed(source.reading)
    opened: list[tuple[str, str]] = []
    for found in _ENVIRONMENT.finditer(source.text, start, at):
        name = found["name"].strip()
        if not printed(found.start()) or name == "document":
            continue
        if found["which"] == "begin":
            opened.append((name, found.group(0) + _arguments(source.text, found.end())))
        elif opened and opened[-1][0] == name:
            opened.pop()
    return outer + tuple(opened)


def _arguments(text: str, at: int) -> str:
    """The groups in brackets or braces written straight after `at`, as they stand: an
    environment's arguments, `{5cm}` of `\\begin{minipage}{5cm}`."""
    end = at
    while end < len(text) and text[end] in "[{":
        closing, depth, index = "]" if text[end] == "[" else "}", 0, end
        while index < len(text):
            char = text[index]
            if char == "\\":
                index += 2
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            if (char == closing and depth == 0) or depth < 0:
                break
            index += 1
        if index >= len(text) or depth < 0:
            break
        end = index + 1
    return text[at:end]


def held(source: Any, start: int, end: int, rule: BoxRule, rules: list[BoxRule]
         ) -> BoxRule | None:  # fmt: skip
    """Another box set apart that the box `rule` standing from `start` to `end` holds, or
    None: written in it, it would be printed in the first box's file and never in its own
    (round 1 of #1083)."""
    return next((other for at, _end, other, _title in latex_spans(source, rules, whole=True)
                 if start < at < end and other.id != rule.id), None)  # fmt: skip


def refused(source: Any, start: int, end: int) -> str | None:
    """What the stretch `start` to `end` of a LaTeX file holds that a box's own document
    cannot print, or None."""
    from manuscript_guard.text.latex.views import bindings

    reading = source.reading

    def within(at: int) -> bool:
        return start <= at < end

    if any(within(at) for at, _end in reading.floats):
        return "a table or a figure"
    if any(within(found.start) for found in bindings(source)[0]
           if found.namespace in ("table", "figure")):  # fmt: skip
        return "a table or a figure"
    if any(within(at) for at, _end, _opened in reading.graphics):
        return "a picture"
    if any(within(found.start) for found in reading.cited):
        return "a citation"
    if any(within(at) for at, _end in reading.pointers):
        return "a cross-reference, whose number is the manuscript's"
    printed = _printed(reading)
    whole = next((found for found in _WHOLE.finditer(source.text, start, end)
                  if printed(found.start())), None)  # fmt: skip
    if whole is not None:
        return f"\\{whole['name']}, which acts on the whole manuscript"
    if any(within(at) for at, _end in reading.references) or any(
        printed(found.start()) for found in _REFERENCE_LIST.finditer(source.text, start, end)
    ):
        return "a reference list"
    return _unbalanced(source.text, start, end, printed)


def _printed(reading: Any):
    """Whether an offset of a file is in what TeX prints or runs: not a comment, an
    `\\iffalse` block, a definition's body or a block the reader skipped."""
    spans = [*reading.comments, *reading.unprinted, *reading.bodies,
             *((block.offset, block.end) for block in reading.skipped)]  # fmt: skip
    return lambda at: not any(low <= at < high for low, high in spans)


def _unbalanced(text: str, start: int, end: int, printed) -> str | None:
    """An environment the stretch closes without opening it, or opens without closing it."""
    opened: list[str] = []
    for found in _ENVIRONMENT.finditer(text, start, end):
        if not printed(found.start()):
            continue
        name = found["name"].strip()
        if found["which"] == "begin":
            opened.append(name)
        elif opened and opened[-1] == name:
            opened.pop()
        else:
            return f"the end of an environment it does not open ({name})"
    if opened:
        return f"an environment it does not close ({opened[-1]})"
    return None


def without(text: str, cut: list[Cut], *, keep_lines: bool) -> str:
    """`text` with each of `cut` taken out, its line breaks kept where `keep_lines`, and an
    `\\endinput` a cut ends on the line of kept where it stood, so that TeX stops there."""
    kept, at = [], 0
    for one in sorted(cut, key=lambda one: one.start):
        kept.append(text[at : one.start])
        if keep_lines:
            kept.append("\n" * text.count("\n", one.start, one.end))
        if one.endinput is not None:
            kept.append(text[one.endinput[0] : one.endinput[1]])
        at = one.end
    return "".join(kept) + text[at:]


def body(cut: Cut, text: str) -> str:
    """What `cut` takes of `text` that its box's document prints: all of it, but the
    `\\endinput` it ends on the line of, which would stop TeX before that document's end."""
    if cut.endinput is None:
        return text[cut.start : cut.end]
    return text[cut.start : cut.endinput[0]] + text[cut.endinput[1] : cut.end]


def preamble(entry: Any) -> str:
    """The entry file's text to past its `\\begin{document}`; `SetApartError` where the
    entry file holds none, since a box's document is made of the manuscript's preamble."""
    body = entry.reading.body_start
    if body <= 0:
        raise SetApartError(
            f"{entry.path}: a box the journal takes as a file of its own is printed with the "
            "manuscript's preamble, and this file holds no \\begin{document} of its own"
        )
    return entry.text[:body]


def box_document(head: str, bodies: list[str]) -> str:
    """A box's own document: the manuscript's preamble, to past its `\\begin{document}`, and
    each part of the box, in order."""
    return head.rstrip("\n") + "\n" + "\n\n".join(body.strip("\n") for body in bodies) + (
        "\n\\end{document}\n"
    )


def wrapped(cut: Cut, body: str) -> str:
    """A part of a box inside the environments it stands in, as `box_document` takes it."""
    opening = "".join(f"{begin}\n" for _name, begin in cut.around)
    closing = "".join(f"\n\\end{{{name}}}" for name, _begin in reversed(cut.around))
    return opening + body.strip("\n") + closing


def by_box(found: list[Cut]) -> dict[str, list[Cut]]:
    """The cuts by the box they are, in the order of the first of each: two sections of one
    box are one document."""
    grouped: dict[str, list[Cut]] = {}
    for one in found:
        grouped.setdefault(one.rule.id, []).append(one)
    return grouped
