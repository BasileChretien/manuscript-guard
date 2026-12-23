"""G2's tables and figures in a paper written outside manuscript-guard: each cited, numbered
in the order of its first citation, and no pointer to one the paper does not have.

`check` counts a project's tables and figures by the bindings that place them
(`gates.pointers`), and a paper audited has none. Here a kind is counted by its legends alone
(Basile, 2026-11-27, wave B): where the legends of a kind read "Table 1" to "Table n" (or
"Figure 1" to "Figure n"), each once, the paper has n of them; any other numbering, or none,
leaves the kind uncounted, and one note says so. Nothing else is counted: G2's first version
counted the tables and pictures it read as well, and failed correct papers by every way of
writing one it missed.

- **A legend** is the first pointer of a line that opens its paragraph, after nothing but
  the marks of emphasis or the `![` of a picture, set off from its title by a stop, a colon,
  a dash no number follows or the end of the marks, as G2 tells a caption from a citation,
  by a space and a capital, as BMC and Springer set one ("Table 1 Baseline
  characteristics"), or alone on its line, the end of a picture's or a link's text and its
  target standing between. Every other pointer is a citation ("as Table 2 shows", "Figures
  1-3 show", a Word cross-reference's link opening a sentence, "**Table 1** lists"), but for
  one G2 reads as a caption and these forms do not ("**Table 1** continued").
- **A picture and the legend under it are one figure** where the picture stands alone, its
  alt text is nothing but its label (`![Figure 1](a.svg)`), and the next paragraph is a
  legend of that kind and number, the main text's or the supplement's alike: the legend
  counts it, and nothing on the picture's line is a legend or a citation (issue #890; Basile,
  2026-12-02). One pair of a kind whose labels differ leaves its kind read as though no
  picture stood over its legend.
- **What a picture says of itself cites nothing** (Basile, 2026-12-02): its file's name, its
  title and its attributes, Word's alt text among them, which pandoc writes there under a
  caption (`![Figure 1. Flow](figure1.png "Figure 1"){alt="Figure 1"}`), and the alt text of
  a picture that is not alone in its paragraph, which pandoc prints nowhere: a backslash after
  it (`![Figure 1](a.png)\\`), words or a comment after it, a pipe table's cell. A legend
  there is read as before; the alt text of a picture alone in its paragraph is the caption
  pandoc prints under it, read as any legend's text is; a comment or a listing over it are
  blocks of their own, and a line shaped as a fence of backticks or a fenced div's line over
  or under it ends its paragraph, wherever it stands (DESIGN.md, Known gaps). Nor does a
  link's definition cite, which pandoc prints nothing of, a picture's written by reference
  among them.
- **The main text's kinds** are held to ICMJE ("Number tables consecutively in the order of
  their first citation in the text"): each cited (`display-not-cited`), the first citations
  in the order of their numbers (`cited-out-of-order`), and none to a number past the last
  legend (`pointer-to-nothing`). The codes are G2's. Where the file holds more tables, or
  more pictures, than the legends number, a pointer past them may be to one whose legend
  the check does not read, and a note says it was not checked (`_counted`).
- **A pointer to the supplement**, "Table S1", "Supplementary Figure 2", "eTable 3", is held
  to the supplement's legends, read in every paper the audit is given, the main text's file
  among them, and only where some are: they are then counted as the main text's are.
- **A LaTeX paper** numbers its own floats, and is held by G2's own reader of one
  (`gates.pointers_latex`), as `check` holds a LaTeX project, with the audit's notes and
  hints rather than a project's.
- **A PDF** is read where its lines were rebuilt into paragraphs (`auditing.pdf`), each
  display a block opening with its legend; where they were not, a legend cannot be told from a
  line of prose, and a note says the PDF was not checked.

Each finding warns, until its code is measured on the corpus of real papers and its severity
follows that (`auditing.measured`, Basile's choice of 2026-11-27).
"""

from __future__ import annotations

import bisect
import re
from dataclasses import dataclass, field, replace
from pathlib import Path

from manuscript_guard.findings import INFO, WARN, Finding
from manuscript_guard.said import reworded, say

GATE = "G2"
#: What `audit` says of a kind it did not count, and of a PDF it did not read for this.
NOT_COUNTED = "displays-not-counted"
#: What it says of a counted kind's pointers past its legends where the file holds more
#: tables or pictures than they number: G2's code for pointers it could not check (the
#: fix-only round on df69672 of #837).
PAST_UNCHECKED = "pointers-unchecked"
#: A legend's line, as the paper sets it: its pointer opens the line, after a Word
#: bookmark, the `![` of a picture or the `[` of a link, and the marks of emphasis, and is
#: set off from its title (see the module's text). A link's or a picture's text may end
#: there, its target after it, and the set-off then follows that. A dash sets a title off
#: where no number or link follows it, as one follows a range's ("Figures 1–3 show",
#: "[Figure 1](#_Ref1)–[Figure 3](#_Ref3) show"), and a panel's letter with a dash and a
#: letter after it opens a range too ("Figures 1A–C show") (rounds 1 and 2 of #837). Any
#: space but a line's end, Word's no-break space among them, stands where a space does.
_LEGEND = re.compile(
    r"[^\S\n]*(?:\[\]\{[^}\n]*\}[^\S\n]*)*(?:!?\[)?(?:\[\]\{[^}\n]*\}[^\S\n]*)*(?:\*\*\*|\*\*|__|\*|_)?[^\S\n]*"
    r"(?i:(?:supplementary|supplemental)[^\S\n]+|e|s)?"
    r"(?i:tables?|figures?|figs?\.?)[^\S\n]*S?\d+"
    r"(?:[A-Za-z](?![\N{EN DASH}\N{EM DASH}-][A-Za-z](?![A-Za-z])))?(?:\*\*\*|\*\*|__|\*|_)?"
    r"(?:[^\S\n]*\](?:\([^)\n]*\))?(?:\{[^}\n]*\})?)?"
    r"(?:[^\S\n]*[.:|]|[^\S\n]*[\N{EN DASH}\N{EM DASH}-](?![^\S\n]*[\d\[])|[^\S\n]+(?=[A-Z])"
    r"|[^\S\n]*$)"
)
#: A picture alone on its line, as pandoc and a person write one, and its alt text.
_ALONE = re.compile(
    r"[^\S\n]*!\[(?P<alt>[^\]\n]*)\]\((?:[^()\n]|\([^()\n]*\))*\)(?:\{[^}\n]*\})?[^\S\n]*"
)
#: A picture, as pandoc writes one: what a figure the file holds may be.
_PICTURE = re.compile(r"!\[[^\]\n]*\]\(")
#: A line's end that ends no paragraph.
_RUNS_ON = r"\n(?![^\S\n]*(?:\n|\Z))"
#: A line shaped as one that opens or closes a fenced div (`::: {#fig-a}`, `:::`), which pandoc
#: 3.9 reads as a block, and one shaped as a fence of backticks, which ends the paragraph over
#: it, where a fence of tildes does not. Either is read so wherever it stands (DESIGN.md,
#: Known gaps).
_DIV_FENCE = re.compile(r"[ ]{0,3}:{3,}[^\S\n]*(?:\{[^}\n]*\}|[^\s{}:]+)?[^\S\n]*:*[^\S\n]*")
_BACKTICKS = re.compile(r"[ ]{0,3}`{3,}[^`\n]*")
#: A picture wherever it stands, as pandoc reads one: its alt text, which may hold an escaped
#: mark, brackets one deep and a line's end, then its file's name and title in round
#: brackets, which may hold round brackets one deep, a name in angle brackets and a line's end
#: (the title on the next line), and its attributes.
_PICTURES = re.compile(
    r"!\[(?P<alt>(?:\\.|[^\\\[\]\n]|" + _RUNS_ON + r"|\[(?:\\.|[^\\\[\]\n])*\])*)\]"
    r"\((?P<target>(?:<[^<>\n]*>|[^()\n]|\([^()\n]*\)|" + _RUNS_ON + r")*)\)"
    r"(?P<attributes>\{[^}\n]*\})?"
)
#: A PDF whose lines could not be rebuilt into paragraphs.
UNREBUILT = ("its lines were not rebuilt into paragraphs, so a table's or a figure's legend "
             "cannot be told from a line of prose, and its tables and figures were not "
             "checked")  # fmt: skip


@dataclass(frozen=True)
class Displays:
    """What one paper gives the check: its findings on the main text's kinds (or a LaTeX
    paper's, all of G2's), its notes, and for the supplement, the numbers its legends give by
    kind and each pointer to the supplement with the finding it would be."""

    findings: tuple[Finding, ...] = ()
    notes: tuple[Finding, ...] = ()
    supplement: dict[str, tuple[int, ...]] = field(default_factory=dict)
    to_supplement: tuple[tuple[str, int, Finding], ...] = ()
    #: How many kinds of the main text were counted, tables and figures of each file: what
    #: says the check ran where it found nothing.
    counted: int = 0

    def mapped(self, back) -> Displays:
        """The same, each finding put back at the paper's own path and line by `back`."""
        return replace(self, findings=tuple(back(f) for f in self.findings),
                       notes=tuple(back(f) for f in self.notes),
                       to_supplement=tuple((kind, number, back(f))
                                           for kind, number, f in self.to_supplement))  # fmt: skip


def of_files(files: dict[str, str], folder: Path) -> Displays:
    """The tables and figures of a paper whose text is `files`, by their names under
    `folder`, read as Markdown (a Word paper converted, a Markdown one, a PDF's rebuilt
    lines), each file a paper of its own."""
    found: list[Finding] = []
    notes: list[Finding] = []
    supplement: dict[str, list[int]] = {}
    to_supplement: list[tuple[str, int, Finding]] = []
    counted = 0
    for name, text in files.items():
        legends, cited = _read(text, folder / name)
        held = _held(text)
        for kind in ("table", "figure"):
            main = [p for p in legends if p.kind == kind and not p.supplementary]
            pointed = [p for p in cited if p.kind == kind and not p.supplementary]
            got, said, checked = _counted(kind, main, pointed, folder / name, held[kind])
            found += got
            notes += said
            counted += checked
            supplement.setdefault(kind, []).extend(
                p.number for p in legends if p.kind == kind and p.supplementary)
            to_supplement += [(kind, p.number,
                               _to_nothing(p, say("the supplement"), folder / name))
                              for p in cited if p.kind == kind and p.supplementary]  # fmt: skip
    return Displays(tuple(found), tuple(notes),
                    {kind: tuple(numbers) for kind, numbers in supplement.items() if numbers},
                    tuple(to_supplement), counted)  # fmt: skip


def of_latex(project) -> Displays:
    """A LaTeX paper's tables and figures, as G2 holds a LaTeX project's: the floats its
    captions number, and its pointers typed and cross-referenced (`gates.pointers_latex`).
    G2's notes and its hint on a pointer to nothing are a project's, which declares in
    paper.yaml what goes to the journal as files; the audit says its own, under the notes on
    what it read (round 1 of #837), and counts the main text's kinds G2 counted."""
    from manuscript_guard.gates.pointers_latex import read_pointers_latex
    from manuscript_guard.text.latex.structure import ENTRY

    read = read_pointers_latex(project)
    # Each warns, as a paper's of another format does, where G2 fails a project.
    found = tuple(replace(f, severity=WARN, **({"hint": _LATEX_TO_NOTHING}
                                               if f.code == "pointer-to-nothing" else {}))
                  for f in read.report.findings if f.severity != INFO)  # fmt: skip
    notes: list[Finding] = []
    counted = 0
    for supplementary in (False, True):
        for kind in ("table", "figure"):
            key = (supplementary, kind)
            if read.total[key] and key not in read.uncounted:
                counted += not supplementary
                continue
            pointed = any((p.supplementary, p.kind) == key for p in read.pointers)
            # A supplement with no float at all was not given, and says nothing, as in a
            # paper of another format.
            if pointed and (key in read.uncounted or not supplementary):
                notes.append(_latex_note(kind, supplementary, key in read.uncounted,
                                         project.path("manuscript") / ENTRY))  # fmt: skip
    return Displays(found, tuple(notes), counted=counted)


#: The hint on a LaTeX paper's pointer past what its floats number.
_LATEX_TO_NOTHING = ("point at a table or figure the paper numbers, with `\\ref` to its "
                     "`\\label`, or give the one it means a float with a `\\caption`")


def _latex_note(kind: str, supplementary: bool, uncounted: bool, path: Path) -> Finding:
    """The note on a kind of a LaTeX paper pointed at and not counted."""
    which = f"{'supplementary ' if supplementary else ''}{kind}s"
    if kind == "table":
        counted = say("supplementary tables") if supplementary else say("tables")
        said = say("its supplement has a table that no float's `\\caption` numbers, so its "
                   "{counted} were not counted" if uncounted and supplementary else
                   "it has a table that no float's `\\caption` numbers, so its {counted} were not "
                   "counted" if uncounted else
                   "tables are pointed at and no float's `\\caption` numbers one, so its "
                   "{counted} were not counted", counted=counted)  # fmt: skip
    else:
        counted = say("supplementary figures") if supplementary else say("figures")
        said = say("its supplement has a figure that no float's `\\caption` numbers, so its "
                   "{counted} were not counted" if uncounted and supplementary else
                   "it has a figure that no float's `\\caption` numbers, so its {counted} were "
                   "not counted" if uncounted else
                   "figures are pointed at and no float's `\\caption` numbers one, so its "
                   "{counted} were not counted", counted=counted)  # fmt: skip
    return Finding(gate=GATE, code=NOT_COUNTED, severity=INFO, path=path, subject=which,
                   message=said)  # fmt: skip


def unread_pdf(path: Path) -> Displays:
    """A PDF whose lines were not rebuilt into paragraphs: its note, and nothing checked."""
    return Displays(notes=(Finding(gate=GATE, code=NOT_COUNTED, severity=INFO, path=path,
                                   message=UNREBUILT,
                                   subject="tables and figures"),))  # fmt: skip


def supplement_findings(read: list[Displays]) -> tuple[list[Finding], list[Finding]]:
    """The pointers to the supplement of every paper `read`, held to the supplement's legends
    read in all of them: findings, and notes where a kind of the supplement is pointed at and
    its legends do not number it 1 to m once each. A kind no paper gives a legend of is not
    checked, and says nothing: the supplement was not given."""
    found: list[Finding] = []
    notes: list[Finding] = []
    for kind in ("table", "figure"):
        numbers = sorted(number for one in read for number in one.supplement.get(kind, ()))
        pointers = [(number, finding) for one in read for k, number, finding in one.to_supplement
                    if k == kind]  # fmt: skip
        if not numbers or not pointers:
            continue
        if numbers != list(range(1, len(numbers) + 1)):
            where = pointers[0][1]
            notes.append(Finding(gate=GATE, code=NOT_COUNTED, severity=INFO, path=where.path,
                                 subject=f"supplementary {kind}s",
                                 message=say(
                                     "the supplement's table legends read {numbers}, not 1 to "
                                     "{count} once each, so its tables were not counted"
                                     if kind == "table" else
                                     "the supplement's figure legends read {numbers}, not 1 to "
                                     "{count} once each, so its figures were not counted",
                                     numbers=numbers, count=len(numbers))))  # fmt: skip
            continue
        found += [_counting(finding, len(numbers)) for number, finding in pointers
                  if number > len(numbers)]  # fmt: skip
    return found, notes


@dataclass(frozen=True)
class _Pointer:
    kind: str
    supplementary: bool
    number: int
    line: int
    shown: str


def _read(text: str, path: Path) -> tuple[list[_Pointer], list[_Pointer]]:
    """The legends and the citations of a text, each in the order it stands."""
    from manuscript_guard.gates.pointers import pointers_at
    from manuscript_guard.text.blocks import find_headings

    lines = text.split("\n")
    starts = [0, *(found.end() for found in re.finditer("\n", text))]
    heads = {bisect.bisect_right(starts, heading.start) for heading in find_headings(text)}
    legends: list[_Pointer] = []
    cited: list[_Pointer] = []
    seen: set[int] = set()
    unread, unprinted = _what_pictures_say(text)
    for at, pointer in pointers_at(_without_definitions(text, unread), path):
        one = _Pointer(pointer.kind, pointer.supplementary, pointer.number, pointer.line,
                       pointer.shown)  # fmt: skip
        first = pointer.line not in seen
        seen.add(pointer.line)
        if first and pointer.line not in heads and _a_legend(lines, pointer.line):
            legends.append(one)
            continue
        if pointer.cites and not _within(unprinted, at):
            cited.append(one)
    # Nothing on a pair's picture line cites: its file's name, title and attributes are blanked,
    # and its alt text is its label alone, a legend.
    over = _over_their_legends(lines, legends)
    return [p for p in legends if p.line not in over], cited


def _what_pictures_say(text: str) -> tuple[str, tuple[tuple[int, int], ...]]:
    """What a picture says of itself, which cites nothing (the author, 2026-12-02): `text`
    with each picture's file name, title and attributes blanked, its brackets and every
    offset kept; and where the alt texts stand that pandoc prints nowhere, those of the
    pictures that are not alone in their paragraphs, each from its first character to past
    its last. A pointer in one may still be a legend, as before. Pictures are read as G2
    reads pointers, with the front matter, listings and comments blanked, and none after a
    backslash, which prints the `!` and a link."""
    shown = _shown(text)
    blanks = tuple(match.span() for match in re.finditer(r"(?m)^[^\S\n]*$", text))
    pieces: list[str] = []
    unprinted: list[tuple[int, int]] = []
    cursor = 0
    for found in _PICTURES.finditer(shown):
        if _escaped(shown, found.start()):
            continue
        for start, end in _unread(found):
            pieces += [text[cursor:start], re.sub(r"[^\n]", " ", text[start:end])]
            cursor = end
        if not _alone(text, shown, found, blanks):
            unprinted.append(found.span("alt"))
    pieces.append(text[cursor:])
    return "".join(pieces), tuple(unprinted)


def _escaped(text: str, at: int) -> bool:
    """Whether the mark at offset `at` is escaped: an odd number of backslashes before it."""
    count = 0
    while count < at and text[at - count - 1] == "\\":
        count += 1
    return count % 2 == 1


def _shown(text: str) -> str:
    """`text` as G2 reads its pointers, its front matter, listings and comments blanked, every
    offset kept."""
    from manuscript_guard.gates.pointers import without_front_matter_kept
    from manuscript_guard.text.blocks import scannable

    return scannable(without_front_matter_kept(text))


def _without_definitions(text: str, unread: str) -> str:
    """`unread`, which is `text` with some of it blanked, with each link definition of `text`
    blanked too, its lines kept: pandoc prints nothing of one, a picture's written by
    reference or a link's (Basile, 2026-12-02), read as G14 reads them, none whose label holds
    a `@` (`text.inline.hidden_definitions`)."""
    from manuscript_guard.text.inline import hidden_definitions

    for start, end in hidden_definitions(text):
        unread = unread[:start] + re.sub(r"[^\n]", " ", unread[start:end]) + unread[end:]
    return unread


def _unread(found: re.Match) -> list[tuple[int, int]]:
    """Where a picture's file name and title stand, inside its round brackets, and its
    attributes, inside their braces."""
    spans = [found.span("target")]
    if found["attributes"] is not None:
        start, end = found.span("attributes")
        spans.append((start + 1, end - 1))
    return spans


def _alone(text: str, shown: str, found: re.Match, blanks: tuple[tuple[int, int], ...]) -> bool:
    """Whether a picture is alone in its paragraph of `text`, between its blank lines `blanks`
    (each a start and an end), as pandoc reads an implicit figure: nothing before it in its
    paragraph but what `shown` blanks, a comment or a listing on lines of its own, and
    nothing before a line shaped as a fence of backticks or a fenced div's line over it,
    which end a paragraph as blocks; and nothing after it up to such a line, a comment, which
    pandoc reads as part of the paragraph, and a backslash among them. Such a line is read so
    wherever it stands (DESIGN.md, Known gaps)."""
    before = bisect.bisect_right([end for _start, end in blanks], found.start()) - 1
    opens = blanks[before][1] if before >= 0 else 0
    after = bisect.bisect_left(blanks, (found.end(), found.end()))
    closes = blanks[after][0] if after < len(blanks) else len(text)
    return (not _ahead(text[opens:found.start()], shown[opens:found.start()]).strip()
            and not _behind(text[found.end():closes]).strip())  # fmt: skip


def _ahead(typed: str, shown: str) -> str:
    """What stands before a picture in its paragraph, `typed` as the text has it and `shown`
    with comments and listings blanked: `shown` after the last line over the picture's own
    that is shaped as a fence of backticks or a div's line."""
    lines = typed.split("\n")[:-1]
    fences = [at for at, line in enumerate(lines) if _ends_a_paragraph(line)]
    return "\n".join(shown.split("\n")[fences[-1] + 1 if fences else 0:])


def _behind(typed: str) -> str:
    """What stands after a picture in its paragraph, up to the first line under the picture's
    own that is shaped as a fence of backticks or a div's line."""
    lines = typed.split("\n")
    cut = next((at for at, line in enumerate(lines) if at and _ends_a_paragraph(line)),
               len(lines))  # fmt: skip
    return "\n".join(lines[:cut])


def _ends_a_paragraph(line: str) -> bool:
    """Whether a line is shaped as a fence of backticks or a fenced div's line, which end a
    paragraph, wherever it stands (DESIGN.md, Known gaps)."""
    return bool(_DIV_FENCE.fullmatch(line) or _BACKTICKS.fullmatch(line))


def _within(spans: tuple[tuple[int, int], ...], at: int) -> bool:
    """Whether offset `at` stands in one of `spans`, each a start and an end past it, in
    order and apart."""
    index = bisect.bisect_right([start for start, _end in spans], at) - 1
    return index >= 0 and at < spans[index][1]


def _over_their_legends(lines: list[str], legends: list[_Pointer]) -> frozenset[int]:
    """The lines of the pictures that say the label of the legend under them and nothing else,
    each one figure with it (issue #890). None of a kind where one such picture stands over a
    legend of its kind with another label, since which of the two is wrong is not said."""
    at = {legend.line: legend for legend in legends}
    over: dict[str, set[int]] = {}
    differing: set[str] = set()
    for picture in legends:
        if not _labelled_alone(lines[picture.line - 1], picture):
            continue
        legend = at.get(_next_paragraph(lines, picture.line))
        if (legend is None or legend.kind != picture.kind
                or _PICTURE.match(lines[legend.line - 1].lstrip())):  # fmt: skip
            continue
        if _same_label(picture, legend):
            over.setdefault(picture.kind, set()).add(picture.line)
        else:
            differing.add(picture.kind)
    return frozenset(line for kind, found in over.items() if kind not in differing
                     for line in found)  # fmt: skip


def _labelled_alone(line: str, pointer: _Pointer) -> bool:
    """Whether a line is a picture and nothing else, its alt text `pointer` and nothing else."""
    found = _ALONE.fullmatch(line)
    return found is not None and " ".join(found["alt"].split()) == pointer.shown


def _same_label(picture: _Pointer, legend: _Pointer) -> bool:
    """Whether two pointers of one kind name one figure as a whole, and not a panel of it."""
    return ((picture.supplementary, picture.number) == (legend.supplementary, legend.number)
            and picture.shown[-1:].isdigit() and legend.shown[-1:].isdigit())  # fmt: skip


def _next_paragraph(lines: list[str], line: int) -> int:
    """The line the paragraph after the one of line `line` opens at, where that line ends its
    own; 0 where it does not, or nothing follows."""
    if line >= len(lines) or lines[line].strip():
        return 0
    return next((at + 1 for at in range(line, len(lines)) if lines[at].strip()), 0)


def _a_legend(lines: list[str], line: int) -> bool:
    """Whether line `line`, from 1, opens its paragraph with a legend."""
    if not 0 < line <= len(lines) or not _LEGEND.match(lines[line - 1]):
        return False
    return line == 1 or not lines[line - 2].strip()


def _held(text: str) -> dict[str, int]:
    """How many tables a text holds, those pandoc writes as pipe and grid tables
    (`text.captioned`), and how many pictures, either of which may be a figure."""
    from manuscript_guard.text.captioned import markdown_captioned

    return {"table": len(markdown_captioned(text)), "figure": len(_PICTURE.findall(text))}


def _counted(kind: str, legends: list[_Pointer], cited: list[_Pointer], path: Path,
             held: int = 0) -> tuple[list[Finding], list[Finding], bool]:  # fmt: skip
    """The findings on one kind of a file's main text, its notes, and whether it was
    counted, which it is where its legends number it 1 to n once each.

    A file that holds more tables, or more pictures, than its legends number (`held`) may
    hold one whose legend the check does not read, in a layout table, inside a picture or
    under a table as pandoc captions one (the corpus run of ea3fc52), and a pointer past the
    legends may be to it: such pointers are said not checked. Which tables and pictures are
    the supplement's, or panels of one figure, the check cannot tell, so it holds the kind
    to the rest, its legends' order and citations, all the same (the fix-only round on
    f0bd603 of #837, after two rounds of guessing at it)."""
    numbers = sorted(p.number for p in legends)
    if not numbers:
        if not cited:
            return [], [], False
        return [], [Finding(gate=GATE, code=NOT_COUNTED, severity=INFO, path=path,
                            subject=f"{kind}s",
                            message="tables are pointed at and no legend numbers one, so its "
                            "tables were not counted" if kind == "table" else
                            "figures are pointed at and no legend numbers one, so its figures "
                            "were not counted")], False  # fmt: skip
    count = len(numbers)
    if numbers != list(range(1, count + 1)):
        return [], [Finding(gate=GATE, code=NOT_COUNTED, severity=INFO, path=path,
                            line=legends[0].line, subject=f"{kind}s",
                            message=say(
                                "its table legends read {numbers}, not 1 to {count} once each, so "
                                "its tables were not counted" if kind == "table" else
                                "its figure legends read {numbers}, not 1 to {count} once each, so "
                                "its figures were not counted", numbers=numbers,
                                count=count))], False  # fmt: skip
    found: list[Finding] = []
    first: dict[int, _Pointer] = {}
    past = [pointer for pointer in cited if pointer.number > count]
    for pointer in cited:
        if pointer.number <= count:
            first.setdefault(pointer.number, pointer)
    notes = [_past_unchecked(kind, past, path, held, count)] if past and held > count else []
    if not notes:
        found += [_counting(_to_nothing(pointer, say("the paper"), path), count)
                  for pointer in past]  # fmt: skip
    # Held among the numbers cited: one cited nowhere is said so below, and is not said to be
    # cited after the next (round 1 of #837).
    for expected, (number, pointer) in zip(sorted(first), first.items(), strict=True):
        if number != expected:
            found.append(Finding(gate=GATE, code="cited-out-of-order", severity=WARN, path=path,
                                 line=pointer.line, context=pointer.shown,
                                 message=say(
                                     "Table {number} is first cited before table {expected}"
                                     if kind == "table" else
                                     "Figure {number} is first cited before figure {expected}",
                                     number=number, expected=expected),
                                 hint="ICMJE: number tables in the order of their first citation "
                                 "in the text, so that the first one cited is 1"
                                 if kind == "table" else
                                 "ICMJE: number figures in the order of their first citation in "
                                 "the text, so that the first one cited is 1"))  # fmt: skip
            break
    by_number = {p.number: p for p in legends}
    found += [Finding(gate=GATE, code="display-not-cited", severity=WARN, path=path,
                      line=by_number[number].line, context=by_number[number].shown,
                      message=say(
                          "Table {number} has its legend in the paper and is cited nowhere in its "
                          "text" if kind == "table" else
                          "Figure {number} has its legend in the paper and is cited nowhere in "
                          "its text", number=number),
                      hint="ICMJE: each table is cited in the text" if kind == "table" else
                      "ICMJE: each figure is cited in the text")
              for number in range(1, count + 1) if number not in first]  # fmt: skip
    return found, notes, True


def _past_unchecked(kind: str, past: list[_Pointer], path: Path, held: int,
                    count: int) -> Finding:  # fmt: skip
    """The note on a kind's pointers past its legends, in a file that holds more tables or
    pictures of it than they number."""
    shown = list(dict.fromkeys(repr(pointer.shown) for pointer in past))
    if kind == "table":
        numbered = say("{count} table" if count == 1 else "{count} tables", count=count)
        said = say("{shown} past its table legends was not checked: it holds {held} tables, and "
                   "its legends number {numbered}, so one of them may be a table whose legend "
                   "the check does not read" if len(shown) == 1 else
                   "{shown} past its table legends were not checked: it holds {held} tables, and "
                   "its legends number {numbered}, so one of them may be a table whose legend "
                   "the check does not read", shown=shown, held=held,
                   numbered=numbered)  # fmt: skip
    else:
        numbered = say("{count} figure" if count == 1 else "{count} figures", count=count)
        said = say("{shown} past its figure legends was not checked: it holds {held} pictures, "
                   "and its legends number {numbered}, so one of them may be a figure whose "
                   "legend the check does not read" if len(shown) == 1 else
                   "{shown} past its figure legends were not checked: it holds {held} pictures, "
                   "and its legends number {numbered}, so one of them may be a figure whose "
                   "legend the check does not read", shown=shown, held=held,
                   numbered=numbered)  # fmt: skip
    return Finding(gate=GATE, code=PAST_UNCHECKED, severity=INFO, path=path,
                   line=past[0].line, subject=f"{kind}s", message=said)  # fmt: skip


def _to_nothing(pointer: _Pointer, where: str, path: Path) -> Finding:
    """The finding on a pointer past the last legend of its kind, to be given that count
    (`_counting`) once it is known: the supplement's is, once every paper is read."""
    number = pointer.number
    if pointer.kind == "table":
        label = say("supplementary table {number}" if pointer.supplementary else "table {number}",
                    number=number)  # fmt: skip
        said = say("{shown} points at {label}, and the legends of {where} number its tables 1 to "
                   "{count}", shown=repr(pointer.shown), label=label, where=where,
                   count=_TO_COUNT)  # fmt: skip
    else:
        label = say("supplementary figure {number}" if pointer.supplementary else
                    "figure {number}", number=number)  # fmt: skip
        said = say("{shown} points at {label}, and the legends of {where} number its figures 1 "
                   "to {count}", shown=repr(pointer.shown), label=label, where=where,
                   count=_TO_COUNT)  # fmt: skip
    return Finding(gate=GATE, code="pointer-to-nothing", severity=WARN, path=path,
                   line=pointer.line, context=pointer.shown, message=said,
                   hint="point at a table the paper has, or give the table its legend"
                   if pointer.kind == "table" else
                   "point at a figure the paper has, or give the figure its legend")  # fmt: skip


#: What stands for a count not known yet in a pointer's finding (`_counting`).
_TO_COUNT = "{count}"


def _counting(finding: Finding, count: int) -> Finding:
    """A pointer's finding with the count of its kind's legends said in it."""
    return replace(finding, message=reworded(
        finding.message, lambda text: text.replace(_TO_COUNT, str(count))))  # fmt: skip


__all__ = ["GATE", "NOT_COUNTED", "PAST_UNCHECKED", "UNREBUILT", "Displays", "of_files",
           "of_latex", "supplement_findings", "unread_pdf"]  # fmt: skip
