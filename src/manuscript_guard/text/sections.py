"""Sections and word counts.

Journals impose limits, and a limit is only checkable if both sides agree on what is being
counted. They rarely say precisely, so the rule used here is written down and reported
alongside the number rather than left implicit:

* Words are whitespace-separated tokens after Markdown syntax, citations, images, tables
  and code have been removed. A citation is not a word the author wrote; a table's contents
  are counted separately by every journal that counts them at all.
* The abstract and the references are counted separately from the main text, because every
  journal treats them separately.
* Headings count towards the main text, because they are printed.
* The main text leaves out what a journal asks for apart from the article's body: the boxes
  its profile declares (the Highlights), the Keywords, and the statements of the back matter
  (Funding, Competing interests, Author contributions). A profile puts the boxes or the
  statements back where the journal's wording says its limit counts them, and the count
  says what it left out (`Apart`, `LeftOut`).
* The YAML front matter does not count, rendered keys included. The build strips it and
  prints the title from paper.yaml, so none of it is in the document a limit is about.

Where a journal counts differently, the profile can say so. Where it does not say, the
count is reported with the rule, so a disagreement is visible rather than mysterious.
"""

from __future__ import annotations

import bisect
import re
from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

from manuscript_guard.classify import is_methods
from manuscript_guard.said import say
from manuscript_guard.text.attributes import strip_attributes
from manuscript_guard.text.blocks import (
    _OLD_SCAN_SKIPPED,
    Heading,
    Unprinted,
    find_headings,
    scannable,
    section_breaks,
)
from manuscript_guard.text.fences import blank_fences
from manuscript_guard.text.masking import NUL, mask, without_front_matter
from manuscript_guard.text.once import read_once
from manuscript_guard.text.placeholders import PLACEHOLDER, VALUE_NAMESPACES
from manuscript_guard.text.reference_lists import unmarked_reference_lists
from manuscript_guard.text.section_names import (
    REFERENCE_WORDS_ELSEWHERE,
    names_abstract,
    names_keywords,
    names_statement,
    plain,
)

# `scannable` moved to `text.blocks` with the heading walk, and `strip_attributes` to
# `text.attributes` so the walk can title headings with it; both are re-exported for the
# callers that learned them here.
__all__ = [
    "Apart",
    "Chain",
    "Counts",
    "LeftOut",
    "HeadingIndex",
    "Section",
    "chain_at",
    "count_words",
    "heading_index",
    "headings",
    "measure",
    "scannable",
    "section_chain",
    "split_sections",
    "strip_attributes",
    "subsections",
]

# Headings are found by `text.blocks`, which reads them as pandoc does: ATX and setext, and
# only where a block starts. Setext mattered because a manuscript written in that style had
# no sections at all as far as G2, G4 and the reporting gate were concerned: no
# required-section check, no abstract, and every `methods_only` rule silently inapplicable.

# An English title is read by its opening word, as it always was: "References and notes"
# is the list. "Literature cited" and "Reference list", which the audit knew and this did
# not (the list under either was prose to G14 on the real-paper corpus), are read whole, as
# the audit and the recycling check read them: "Reference list screening" is a systematic
# review's subsection (round 1 of #623). A title in another language is read whole too,
# with only punctuation after it: German "Literatur" opens "Literatur und
# Forschungsstand", a review of the literature, and Italian's "Bibliografia" opens a section
# on how the literature was searched.
_REFERENCES = re.compile(
    r"^\s*(?:(?:references|bibliography|works\s+cited)\b"
    r"|(?:literature\s+cited|reference\s+list)\W*$"
    rf"|(?:{REFERENCE_WORDS_ELSEWHERE})\W*$)",
    re.IGNORECASE,
)

_TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)
_TABLE_CAPTION = re.compile(r"^\s*:\s+.+$", re.MULTILINE)
_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
#: A figure placed by hand, as pandoc numbers one (`implicit_figures`): an image with a
#: caption, its alternative text, alone on its line, at most three spaces in, its attributes
#: after it. `_figures_placed` holds the line to a paragraph of its own. The caption may hold
#: a bracketed pair, the target a pair of parentheses and a title.
_FIGURE_LINE = re.compile(
    r"[ ]{0,3}!\[(?P<caption>(?:[^\[\]\n]|\[[^\[\]\n]*\])*)\]"
    r"\((?:[^()\n]|\([^()\n]*\))*\)(?:\{[^{}\n]*\})?[ \t]*"
)
#: A line that ends the paragraph above it, as a blank line does: an ATX heading.
_ATX_LINE = re.compile(r"[ ]{0,3}#{1,6}(?:[ \t].*)?")

# Code, stripped here rather than borrowed from `mask()`. The two were sharing one answer to
# two different questions — "where is a digit not a claim?" and "what would a journal count?"
# — and the answers have now diverged: inline code and fenced blocks render, so G2 reads
# them, while a journal counting body prose does not count a code listing. Sharing the mask
# meant widening the gate silently changed every word count in the toolkit.
_INLINE_CODE = re.compile(r"`[^`\n]+`")
_MD_SYNTAX = re.compile(r"[*_`~>#\[\]|]")


@dataclass(frozen=True)
class Section:
    title: str
    level: int
    #: The section's own text, up to the next heading of any level. The bodies of a
    #: document's sections partition it, so they can be summed without counting twice.
    body: str
    line: int
    #: Everything under the heading, subsections included: up to the next heading at this
    #: level or above. What a caller asking for "the Methods" means.
    enclosed: str = ""

    @property
    def is_abstract(self) -> bool:
        return names_abstract(self.title)

    def names_abstract(self, named: str | None) -> bool:
        """Whether this is the abstract, where a journal profile may give it another title."""
        return names_abstract(self.title, named)

    @property
    def is_references(self) -> bool:
        """Whether the heading names the reference list, read as printed (`plain`): with
        its number taken off, "VII. References" or "7. References", and its marks, as the
        recycling check reads it. Read as typed, the list under either was main text to G4's
        count and prose to G14."""
        return bool(_REFERENCES.match(plain(self.title)))


def heading_index(text: str) -> list[Heading]:
    """Every section break, computed once so a caller can ask about many offsets cheaply.

    `section_chain` rescans the whole document — blanking fences, HTML comments and front
    matter, then walking it line by line. G2 called it once per atom, which is quadratic: a
    paragraph written on one long line with 20,000 numbers spent three minutes re-deriving
    the same heading list 20,000 times. The scan is unavoidable; doing it per file rather
    than per number is not.

    The printed headings, and the lines shaped like headings that pandoc prints as text,
    titled `Unprinted`: see `section_breaks`. For the headings a reader sees, as a word
    count or a required-section check wants them, use `split_sections` or `headings`.
    """
    return HeadingIndex(section_breaks(text), text)


class Chain(tuple):
    """The headings enclosing a place, outermost first, and `printed`: the same chain as a
    reader of the built document has it, from the headings pandoc prints alone and the lines
    printed as text that say Results.

    `is_methods` asks both. A line pandoc prints as text can end a section for the gates;
    counted alone, "# of reports" wrapped to the start of a line closed the Results, and a
    "Sensitivity analyses" under it read as Methods, where the reader sees it in the
    Results.
    """

    printed: tuple[str, ...]

    def __new__(cls, titles: tuple[str, ...], printed: tuple[str, ...]) -> Chain:
        chain = super().__new__(cls, titles)
        chain.printed = printed
        return chain


class HeadingIndex(list):
    """Section breaks in document order, with the chain after each worked out once.

    `chain_at` walked every heading before a number, for every number: 4,000 headings and
    12,000 numbers took 50 s in G2. Found by bisection, it is a lookup.
    """

    def __init__(self, headings: list[Heading], text: str | None = None) -> None:
        from manuscript_guard.classify import rules_out_methods

        super().__init__(headings)
        self.starts = [found.start for found in self]
        self.chains: list[Chain] = []
        every: list[tuple[int, str]] = []
        printed: list[tuple[int, str]] = []
        shown = scannable(text) if text is not None else None
        for found in self:
            # A line printed as text stays off the printed chain, unless it says Results:
            # there it can only keep the Results in place. Off it, a later line printed as
            # text took it off the other chain as well, and left both saying Methods.
            both = type(found.title) is not Unprinted or rules_out_methods(found.title)
            # Printed as text, it takes the old scan's level on the other chain too:
            # `#<nbsp>Outcomes` over `---`, a paragraph's text under a wrongly placed
            # `# Methods`, nested under it at the underline's level, where `main` read a
            # level-1 heading that closed it.
            unprinted = type(found.title) is Unprinted
            for stack in (every, printed) if both else (every,):
                level = (
                    _printed_level(found, shown)
                    if stack is printed or unprinted
                    else found.level
                )
                while stack and stack[-1][0] >= level:
                    stack.pop()
                stack.append((level, found.title))
            self.chains.append(
                Chain(tuple(t for _l, t in every), tuple(t for _l, t in printed))
            )


# Where the scan before the walk read an ATX heading: its `^#{1,6}\s+` at the margin, where
# `\s` is a no-break space too. At a setext title the underline is always there for the rest
# of that pattern to take.
_OLD_SCAN_ATX_LEVEL = re.compile(r"(#{1,6})\s")


def _printed_level(found: Heading, shown: str | None) -> int:
    """A heading's level on the printed chain, and a line printed as text's on both.

    A setext title that is an ATX line at the margin, `## Outcomes` over `===` say, is a
    heading pandoc prints at the underline's level, which is how the walk places it, and the
    scan before the walk read it at its hash count. Where the walk wrongly placed a heading,
    under a stray `</script>` say, the two readings nest differently: pandoc's level-1
    "## Outcomes" closed a Results that `main`'s level 2 kept open. So the printed chain takes
    the hash count, and both readings must say Methods. The count is read in `shown`, the
    text as `scannable` shows it, where the old scan read it: only a `#` at the margin, so
    an indented ` # Y`, or one after a comment, which popped a Results the printed chain
    still held, keeps the underline's level, and a `##` inside a comment is not counted.
    Without the text, only a `# X` over a `-` rule is known to be one, and it takes level 1."""
    if not found.setext:
        return found.level
    if shown is None:
        return 1 if _hash_over_rule(found) else found.level
    old = _OLD_SCAN_ATX_LEVEL.match(shown, found.start)
    return len(old.group(1)) if old else found.level


def _hash_over_rule(found: Heading) -> bool:
    """A `# X` line over a `-` rule: a level-2 heading titled "# X" to pandoc, which the scan
    before the walk read as a level-1 heading "X" (`_printed_level`)."""
    return (
        found.setext
        and found.level == 2
        and found.title[:1] == "#"
        and found.title[1:2] in (" ", "\t", "")
    )


def chain_at(index: list[Heading], offset: int) -> Chain:
    """The enclosing heading chain at `offset`, from a precomputed index."""
    if not isinstance(index, HeadingIndex):
        index = HeadingIndex(index)
    before = bisect_right(index.starts, offset)
    return index.chains[before - 1] if before else Chain((), ())


@dataclass(frozen=True)
class Note:
    """A footnote's definition: where its text runs in the file, and where it is
    referenced, which is where pandoc prints it."""

    start: int
    end: int
    references: tuple[int, ...]
    # A heading chain of the references, found when the note is: the first in Methods and
    # the first elsewhere, since a verdict turns on its section only through `is_methods`.
    chains: tuple[tuple[str, ...], ...] = ()


# A footnote's marker, as referenced or, at the start of a line and before a colon, defined.
# Pandoc's labels hold no space and match case and all.
_NOTE_MARKER = re.compile(r"\[\^(?P<label>[^\]\s]+)\]")
_NOTE_DEFINITION = re.compile(r"[ ]{0,3}\[\^(?P<label>[^\]\s]+)\]:")
# A line that may start a block of its own, which ends a definition's first paragraph here
# whether or not it would for pandoc: a heading, a quotation, a listing, raw markup, a table,
# a caption or definition, a rule or a list item, or another footnote.
_MAY_START_BLOCK = re.compile(r"[ ]{0,3}(?:[#>`~<|:*+=_-]|\d+[.)]|\[\^)")
_INDENTED = re.compile(r"(?: {4}|\t)")


def _ends_a_note(found: Heading, shown: str) -> bool:
    """Whether a heading refuses a `[^n]:` definition on its line and ends a note's text.

    A heading pandoc prints does, and so does a setext title printed as text that the scan
    before the walk read: `Text` / `[^a]: As reported.[^n]` / `---` is a paragraph to pandoc,
    and `main` refused the definition, so the `[^n]` on it counted as a reference. Not a title
    `main` never read, which it never let end a note: an empty `##` titled with the `[^n]:`
    line under it, or a lazy line of the note starting `>` or `|` over `---`."""
    if type(found.title) is not Unprinted:
        return True
    end = shown.find("\n", found.start)
    line = shown[found.start : end if end != -1 else len(shown)]
    return found.setext and not _OLD_SCAN_SKIPPED.match(line)


def footnote_index(text: str, *, unreferenced: bool = False) -> list[Note]:
    """Every footnote definition in `text` with the references that print it; with
    `unreferenced`, one nothing references too, with none, which pandoc does not print
    (round 3 of step 11).

    Pandoc prints a footnote where it is referenced, and G2 read its numbers under the
    section its definition line sits in only: a finding referenced from Results and defined
    under Methods, `p < 0.001`, passed as the alpha chosen in advance. So a note's text is
    also read where it is referenced (`chains_at`).

    Its text is the definition's line, the lines under it up to a blank one or one that may
    start a block of its own, and after blank lines each block indented four spaces or a
    tab. That is pandoc's reading of a plain note, not of every note: review found a `[^n]:`
    line pandoc reads as the paragraph above's, and paragraphs a list item or a comment
    holds, taken for a note's text. Since a number is still judged where it stands, such a
    misreading only adds a section it must pass in. A reference inside a definition is not
    counted. Code, comments and the front matter are read as `scannable` leaves them, blank.
    Headings refuse a definition and end a note's text where `main` read one (`_ends_a_note`).
    """
    shown = scannable(text)
    found_headings = heading_index(text)
    headings = {found.start for found in found_headings if _ends_a_note(found, shown)}
    lines: list[tuple[int, str]] = []
    offset = 0
    for line in shown.split("\n"):
        lines.append((offset, line))
        offset += len(line) + 1
    spans: list[tuple[int, int, str]] = []
    index = 0
    while index < len(lines):
        start, line = lines[index]
        defined = _NOTE_DEFINITION.match(line)
        if defined is None or start in headings:
            index += 1
            continue
        last = index
        index += 1
        while index < len(lines):
            at, line = lines[index]
            if not line.strip() or at in headings or _MAY_START_BLOCK.match(line):
                break
            last, index = index, index + 1
        while index < len(lines):
            ahead = index
            while ahead < len(lines) and not lines[ahead][1].strip():
                ahead += 1
            block = ahead
            while block < len(lines) and lines[block][1].strip():
                if not _INDENTED.match(lines[block][1]):
                    break
                block += 1
            if block == ahead or (block < len(lines) and lines[block][1].strip()):
                break
            last, index = block - 1, block
        end = lines[last][0] + len(lines[last][1])
        spans.append((start, end, defined.group("label")))
    references: dict[str, list[int]] = {}
    defined = [Note(low, high, ()) for low, high, _label in spans]
    for found in _NOTE_MARKER.finditer(shown):
        if _containing(defined, found.start()) is None:
            references.setdefault(found.group("label"), []).append(found.start())
    return [
        Note(
            low,
            high,
            tuple(references.get(label, ())),
            _one_of_each_kind(chain_at(found_headings, at) for at in references.get(label, ())),
        )
        for low, high, label in spans
        if unreferenced or label in references
    ]


def _one_of_each_kind(chains) -> tuple[tuple[str, ...], ...]:
    """The first of `chains` in Methods and the first elsewhere. A number's verdict turns on
    its section only through `classify.is_methods`, so one chain of each kind is judged as
    all of them would be; a note referenced from a thousand sections, each judged, made a
    note of a thousand numbers take minutes (the fix-only review of #77)."""
    kinds: dict[bool, tuple[str, ...]] = {}
    for chain in chains:
        kinds.setdefault(is_methods(chain), chain)
        if len(kinds) == 2:
            break
    return tuple(kinds.values())


def _containing(notes: list[Note], offset: int) -> Note | None:
    """The note, of those in document order and apart, whose text holds `offset`."""
    at = bisect.bisect_right(notes, offset, key=lambda note: note.start) - 1
    return notes[at] if at >= 0 and notes[at].end > offset else None


def chains_at(
    index: list[Heading], notes: list[Note], offset: int
) -> tuple[tuple[str, ...], ...]:
    """Every heading chain a number at `offset` is judged under, and must pass under each:
    where it stands, and, inside a footnote's definition, where each reference to it stands.

    Where it stands is kept for a footnote's text too, although pandoc prints it at the
    references. Judged at the references alone, a claim the gates took for a note's text and
    pandoc prints where it stands passed: a `[^n]:` line under a paragraph's last line, which
    pandoc reads as that paragraph's, or a paragraph a list item or a comment holds (review
    of #77). Judged in both places, a number can only fail more than it did, never pass what
    it failed before, however the note's end is misread. A reference's chain is added only
    when it is of the other kind than where the number stands, Methods or not, since that
    is all a verdict reads of a section: two chains at most, however often the note is
    referenced and from however many sections."""
    here = chain_at(index, offset)
    note = _containing(notes, offset)
    if note is None:
        return (here,)
    kind = is_methods(here)
    return (here, *(chain for chain in note.chains if is_methods(chain) != kind))


def section_chain(text: str, offset: int) -> tuple[str, ...]:
    """Every heading enclosing `offset`, outermost first.

    A chain rather than the nearest heading, because the nearest one is often a subsection
    whose own title says nothing: `### Sensitivity analyses` under `## Methods` is still
    Methods, and answering with just "Sensitivity analyses" would make a threshold stated
    there look like a reported result.

    Used by G2 to ask where a number sits, since two rules mean different things in
    different places: `p < 0.05` in Methods is the alpha the author chose, and in Results
    it is a finding.
    """
    return chain_at(heading_index(text), offset)


@read_once
def split_sections(text: str) -> list[Section]:
    """Every heading, in document order, each with its own text and everything under it.

    This used to say "subsections stay inside their parent's body" while the body stopped
    at the next heading of any level. Every caller that wanted a whole section got its
    first paragraphs: the design gate called a Population written under `### Inclusion` a
    heading with nothing under it, and a parameter stated under `## Statistical analysis`
    was reported absent from the Methods. Both answers are carried now — `body` to sum,
    `enclosed` to read — so no caller has to guess which one it was given.
    """
    matches = find_headings(text)
    if not matches:
        return [Section(title="", level=0, body=text, line=1, enclosed=text)]

    sections: list[Section] = []
    preamble = text[: matches[0].start].strip()
    if preamble:
        sections.append(Section(title="", level=0, body=preamble, line=1, enclosed=preamble))

    for index, found in enumerate(matches):
        end = matches[index + 1].start if index + 1 < len(matches) else len(text)
        closes = next(
            (later.start for later in matches[index + 1 :] if later.level <= found.level),
            len(text),
        )
        # Past the heading itself: the `#` line, or the title plus its underline. Asked of the
        # heading rather than its first character: `## Methods` over an underline is a
        # setext title to pandoc.
        body_from = text.find("\n", found.start)
        if body_from != -1 and found.setext:
            body_from = text.find("\n", body_from + 1)
        opens = body_from if body_from != -1 else found.start
        sections.append(
            Section(
                title=found.title,
                level=found.level,
                body=text[opens:end],
                line=text.count("\n", 0, found.start) + 1,
                enclosed=text[opens:closes],
            )
        )
    return sections


def subsections(sections: list[Section], index: int) -> list[Section]:
    """The section at `index` and every section nested under it, in order."""
    level = sections[index].level
    nested = [sections[index]]
    for later in sections[index + 1 :]:
        if later.level <= level:
            break
        nested.append(later)
    return nested


def headings(text: str) -> list[str]:
    return [found.title for found in find_headings(text)]


# A line of dashes, in groups or not. Under a line pandoc reads a setext underline in it;
# over one, YAML with three at the margin, a table's rule with two or more, and an empty
# list item with one.
_DASH_LINE = re.compile(r"^[ ]{0,3}(?:-[ \t]*)+$")
# Dashes ending a line that opens with something pandoc starts a block behind: block-level
# HTML tags or comments, a TeX command with its groups, or list, definition or footnote
# markers, nested or not. Pandoc reads the dashes there as YAML or a table's rule. Inline
# markup, `m<sup>2</sup> ---` or `[drug]{.smallcaps} --`, starts no block, and is prose.
# Pandoc's block-level tags, and those it takes for a block or inline as it finds them.
_BLOCK_TAGS = (
    "address|applet|area|article|aside|audio|blockquote|body|button|canvas|caption|center|"
    "col|colgroup|dd|del|details|dialog|dir|div|dl|dt|embed|fieldset|figcaption|figure|"
    "footer|form|frameset|h[1-6]|head|header|hgroup|hr|html|iframe|ins|isindex|legend|li|"
    "link|main|map|math|menu|meta|nav|noframes|noscript|object|ol|optgroup|option|output|p|"
    "param|pre|progress|script|section|source|style|summary|svg|table|tbody|td|template|"
    "textarea|tfoot|th|thead|title|tr|track|ul|video"
)
# One thing a line may open with that pandoc starts a block behind: a list, definition or
# footnote marker, a task's box after it; a block-level tag, a comment or a processing
# instruction; a TeX command, starred or not, with its bracketed arguments and then its
# groups, three deep. The alternatives read any text one way only: a roman numeral has two
# letters or more, since one is a letter's; a comment ends at its first `-->`; and a
# command's name takes every letter, as TeX reads it. Pandoc takes brackets as a command's
# argument only before its groups: `\vspace{1em}[^x] ---` is the command, then text. The
# definitions it reads by their own shape, `\newcommand{\foo}[1]{bar}` or
# `\newtheorem{thm}{Theorem}[section]`, take brackets between and after their groups too,
# and are read that way; no other command matches their alternative. It
# takes `[^1]` as one colon or not, and `\newpage[^1]: ---` is the command, then text; the
# pattern reads `[^1]:` there as a footnote's marker instead, so that the marker's
# alternative and the argument's never both match, and the line is refused either way.
# Where one line could be read two ways, a line of a few hundred items took minutes, and
# reading `[^1]:` both ways made the follow-ups' first version hang. A command's star is
# taken whenever it is there, since `\newcommand* ` is not the command and a `* ` marker.
_GROUP = r"\{(?:[^{}\n]|\{(?:[^{}\n]|\{[^{}\n]*\})*\})*\}"
_ARGUMENT = r"\[[^\]\n]*\](?!:)|\[(?!\^)[^\]\n]*\](?=:)"
_DEFINITION = (
    r"(?:(?:re)?newcommand|providecommand|DeclareRobustCommand|DeclareMathOperator"
    r"|(?:re)?newenvironment|provideenvironment|newtheorem|titleformat)(?![A-Za-z@])"
)
_STAR = r"(?:\*|(?!\*))"
_OPENER_ITEM = (
    r"(?:(?:[*+:~-]|\(?(?:\d{1,9}|#|@[\w-]*|[A-Za-z]|[ivxlcdmIVXLCDM]{2,})[.)]"
    r"|\[\^[^\]\n]*\]:)(?:[ \t]+\[[ xX]\])?[ \t]+"
    r"|<(?:/?(?:" + _BLOCK_TAGS + r")\b[^>\n]*|!--(?:[^-]|-(?!->))*--|\?[^>\n]*\?)>[ \t]*"
    r"|\\" + _DEFINITION + _STAR + r"(?:[ \t]*(?:" + _GROUP + r"|" + _ARGUMENT + r"))*[ \t]*"
    r"|\\(?!" + _DEFINITION + r")[A-Za-z@]+(?![A-Za-z@])" + _STAR +
    r"(?:[ \t]*(?:" + _ARGUMENT + r"))*(?:[ \t]*" + _GROUP + r")*[ \t]*)"
)
_OPENERS = re.compile(r"[ ]{0,3}" + _OPENER_ITEM + r"+", re.IGNORECASE)


def _opens_block(line: str) -> bool:
    """Whether `line` is things pandoc starts a block behind, then three dashes or more.

    Two are an en dash, and no YAML opens on them. The dashes are split off by reading back
    from the end, so only the front is left to the pattern: matched whole, a line of dash
    markers could be divided between the markers and the dashes as many ways as it had."""
    tail = line.find("-", len(line.rstrip("- \t")))
    return (
        tail > 0
        and line.count("-", tail) >= 3
        and _OPENERS.fullmatch(line, 0, tail) is not None
    )
# A line inside a quotation: its dashes are the quotation's (see Known gaps).
_QUOTED = re.compile(r"^[ ]{0,3}>")


def _blank(line: str) -> bool:
    return not line.strip(" \t\r")


def rules_opening_blocks(text: str) -> list[int]:
    """The lines, numbered from 1, of each line of dashes below the front matter with a line
    directly above or under it.

    Pandoc reads a line of dashes under a line as that line's setext underline, and over one
    as the start of YAML metadata, when the lines under it are a mapping, or of a table. A
    YAML block is merged over the document's metadata, and a table's lines are cells; the
    gates read prose, and took a closing rule for an underline. Modelling pandoc's readers
    did not hold up in review, and neither did an exemption for the underline of a plain
    title: four reviews each found titles pandoc reads otherwise, under a comment, a listing
    or a quotation, or holding a placeholder. So a line of dashes passes only between blank
    lines, where pandoc reads nothing but a thematic break, and a heading is written with
    `#`. Dashes ending a line after markup or a list marker are refused wherever they are:
    pandoc starts a block behind either. A line in code, a comment or the front matter is
    not read. A YAML block of the body is read: its dashes are what is refused. Blanked as
    the heading reads blank it (#85), it passed `check`.
    """
    shown = scannable(text, metadata=False).split("\n")
    source = text.split("\n")
    found = []
    for number, line in enumerate(shown):
        # A comment that closes on this line is blanked in front of what follows, and pandoc
        # reads on from its `-->`, spaces and tabs skipped, as from the margin.
        bare = source[number].rstrip("\r")
        closes = bare.rfind("-->")
        if closes >= 0 and not line[: closes + 3].strip():
            line, bare = line[closes + 3 :].lstrip(" \t"), bare[closes + 3 :].lstrip(" \t")
        visible = line.rstrip(" \t\r").endswith("-")
        if (
            visible
            and not _QUOTED.match(bare)
            and not _DASH_LINE.match(line.rstrip("\r"))
            and _opens_block(bare)
        ):
            found.append(number + 1)
            continue
        if not _DASH_LINE.match(line.rstrip("\r")):
            continue
        above = source[number - 1] if number else ""
        below = source[number + 1] if number + 1 < len(source) else ""
        if not (_blank(above) and _blank(below)):
            found.append(number + 1)
    return found


#: The word a binding's printed words are counted as, once each.
_A_WORD = "w"


def _bindings_as_printed(text: str, printed: Mapping[str, str] | None) -> str:
    """`text` with each binding that prints words into its paragraph made as many words:
    a pointer two ("Table 2"), its number alone one, and a value the words of its printed
    form, `printed` giving it by its name ("results.cohort.n"), or one word where it is not
    given. An anchor and a block print no word of the text, and stay for `mask` to take."""

    def words(match: re.Match[str]) -> str:
        namespace = match["ns"]
        if namespace == "ref":
            count = 2
        elif namespace == "num":
            count = 1
        elif namespace in VALUE_NAMESPACES:
            shown = None if printed is None else printed.get(f"{namespace}.{match['key']}")
            count = 1 if shown is None else sum(
                1 for token in shown.split() if any(c.isalnum() for c in token))  # fmt: skip
        else:
            return match.group(0)
        return " ".join([_A_WORD] * count) or " "

    return PLACEHOLDER.sub(words, text)


def count_words(text: str, printed: Mapping[str, str] | None = None) -> int:
    """Words a journal would count: prose, without citations, tables, images or markup. A
    bound pointer and a bound value count the words they print (`_bindings_as_printed`;
    F12 of the Known-gaps triage, Basile, 2026-12-10)."""
    # Front matter goes whole, rendered keys included. G2 reads the title and abstract out of
    # it because pandoc renders them, but the build strips the block, and a journal counts a
    # title and an abstract against limits of their own, not against the body.
    stripped = blank_fences(without_front_matter(text))
    stripped = _INLINE_CODE.sub(" ", stripped)
    stripped = _bindings_as_printed(stripped, printed)
    stripped = mask(stripped)  # removes citations, URLs, placeholders
    stripped = stripped.replace("\x00", " ")
    stripped = _IMAGE.sub(" ", stripped)
    stripped = _TABLE_ROW.sub(" ", stripped)
    stripped = _TABLE_CAPTION.sub(" ", stripped)
    stripped = _MD_SYNTAX.sub(" ", stripped)
    return len([token for token in stripped.split() if any(c.isalnum() for c in token)])


def _figures_placed(text: str) -> int:
    """The figures placed by hand that pandoc numbers: each image with a caption alone in a
    paragraph of its own, out of comments, fences and YAML blocks (`scannable`). Not an image
    in a sentence, nor one with no caption, which pandoc prints as an image and numbers not.
    One in a list, a block quotation or a div, or written by reference, `![caption][ref]`, is
    a figure to pandoc and not counted here (Known gaps)."""
    lines = scannable(text).split("\n")
    found = 0
    for at, line in enumerate(lines):
        placed = _FIGURE_LINE.fullmatch(line.rstrip("\r"))
        if placed is None or not placed["caption"].strip():
            continue
        above = lines[at - 1] if at else ""
        below = lines[at + 1] if at + 1 < len(lines) else ""
        if (not above.strip() or _ATX_LINE.fullmatch(above)) and not below.strip():
            found += 1
    return found


#: The parts of the main text its count leaves out (Drug_Japan D40): the boxes a journal's
#: profile declares, the Keywords, and the statements of the back matter. A profile counts
#: the first or the last back in (`limits.main_text_includes`); the Keywords never.
BOXES, KEYWORDS, STATEMENTS = "boxes", "keywords", "statements"
#: Markdown's emphasis marks at the edge of a word, as `text.boxes` takes them off a title.
_EDGE_MARKS = re.compile(r"(?<!\w)[*_]+|[*_]+(?!\w)")
#: What may follow a statement's name in its heading once a required statement's pattern has
#: found the name: the word a statement's title may end on, as `STATEMENT_NAMES` takes it, an
#: aside in brackets and stops, "Author contributions (CRediT)", "Funding statement". Any
#: other word makes the title the body's: "Funding sources of the included trials" (round 1
#: of #1030).
_ASIDE = re.compile(r"(?:\s+(?:statements?|declarations?|disclosures?|section))?"
                    r"\s*(?:\([^()]*\)|\[[^\[\]]*\])?\W*", re.IGNORECASE)
_MARKS = re.compile(r"#+ ")


def _shown(title: str) -> str:
    """A heading's title as its words read: its number and its marks of emphasis off, as a
    box's title is read; `plain` leaves "1. **Keywords**" as "**Keywords"."""
    return _EDGE_MARKS.sub("", plain(title)).strip()


def heading_line(title: str, level: int) -> str:
    """A heading's line as a required statement's pattern reads it: `#` marks for its level
    and its title as its words read (`_shown`), whatever form it is written in, numbered, in
    bold or underlined."""
    return "#" * max(level, 1) + " " + _shown(title)


@dataclass(frozen=True)
class LeftOut:
    """A part of the main text its count left out: its group (`BOXES`, `KEYWORDS` or
    `STATEMENTS`), the title it opens under, and its words, its title's and its
    subsections' with them."""

    group: str
    title: str
    words: int


@dataclass(frozen=True)
class Apart:
    """What the count of the main text leaves out besides the Abstract and the References,
    as a journal's profile says it: `boxes`, each box it declares as `text.boxes.box_rules`
    reads it, so that the count leaves out what G4's checks of the boxes read as a box;
    `statements`, the patterns of its required statements; and `includes`, the groups its
    limit counts (`limits.main_text_includes`). With no profile, the statements the code
    names (`section_names.names_statement`) and the Keywords are left out, and no box.

    A journal asks for its boxes, its keywords and its declarations apart from the article's
    body, and counted with it a body under the limit was reported over it: 8,351 words for
    8,105 (Drug_Japan D40)."""

    boxes: tuple[Any, ...] = ()
    statements: tuple[str, ...] = ()
    includes: frozenset[str] = frozenset()

    def group_of(self, title: str, line: str, *, at_top: bool) -> str | None:
        """The group a section titled `title`, on the heading's `line` (`heading_line`),
        opens, or None where it is the body's. A box at any depth, as G4's checks of the
        boxes find one. The Keywords and a statement only where `at_top`: no heading encloses
        it and it stands before the body's first section or after its last (`_body_span`).
        Under the Methods, "Ethics approval" and "Keywords" are the body's, and so is "Ethical
        considerations" between the Methods and the Results (round 1 of #1030). A statement is
        one the code names, or one whose whole title a required statement's pattern names
        (`_found`): "Author contributions (CRediT)", not "Funding sources of the included
        trials"."""
        if BOXES not in self.includes and any(rule.names(title) for rule in self.boxes):
            return BOXES
        if not at_top:
            return None
        shown = _shown(title)
        if names_keywords(shown):
            return KEYWORDS
        if STATEMENTS in self.includes:
            return None
        if names_statement(shown) or any(_found(pattern, line) for pattern in self.statements):
            return STATEMENTS
        return None


def _found(pattern: str, line: str) -> bool:
    """Whether a profile's pattern names the whole title of a heading's `line`
    (`heading_line`), as G4 looks for a required statement by it: a match that opens no later
    than the title and closes at a word's end, after which the title holds at most an aside in
    brackets (`_ASIDE`). The patterns a profile copies from the template open the heading
    alone, `^#+\\s*(funding|...)`, and so took "Funding sources of the included trials" for a
    statement (round 1 of #1030). Never where it is no regular expression, which G4 reports."""
    marks = _MARKS.match(line)
    start = marks.end() if marks else 0
    try:
        matches = list(re.finditer(pattern, line, re.IGNORECASE | re.MULTILINE))
    except re.error:
        return False
    for match in matches:
        end = match.end()
        while start < end < len(line) and line[end - 1].isalnum() and line[end].isalnum():
            end += 1
        if match.start() <= start < end and _ASIDE.fullmatch(line, end):
            return True
    return False


def _body_span(sections: list[Section], abstract_title: str | None,
               apart: Apart) -> tuple[int, int] | None:  # fmt: skip
    """The places in `sections` of the body's first and last section under no heading, or
    None where it has none: not the Abstract, a box, the Keywords or a statement, whatever a
    profile counts back in, nor anything from the References on, where an appendix, the
    tables or the legends stand. The Keywords and the statements are left out of the main
    text only before the first or after the last (round 1 of #1030: "Ethical considerations"
    between the Methods and the Results was left out of it)."""
    named = replace(apart, includes=frozenset())
    chain: list[Section] = []
    body: list[int] = []
    for place, section in enumerate(sections):
        while chain and chain[-1].level >= section.level:
            chain.pop()
        at_top = all(s.level == 0 for s in chain)
        chain.append(section)
        if not at_top or not section.level:
            continue
        if section.is_references:
            break
        if section.names_abstract(abstract_title):
            continue
        line = heading_line(section.title, section.level)
        if named.group_of(section.title, line, at_top=True) is None:
            body.append(place)
    return (body[0], body[-1]) if body else None


def left_out_said(left_out: tuple[LeftOut, ...]) -> str:
    """What the count left out, as a finding says it: each box and the Keywords by their
    titles, the statements by their number, each with its words. "the Highlights (55), the
    Keywords (11) and 5 statements (180)"; "" where nothing was left out."""
    parts = [say("the {title} ({words})", title=plain(one.title), words=one.words)
             for one in left_out if one.group != STATEMENTS]  # fmt: skip
    statements = [one.words for one in left_out if one.group == STATEMENTS]
    if statements:
        parts.append(say(
            "1 statement ({words})" if len(statements) == 1 else "{count} statements ({words})",
            count=len(statements), words=sum(statements)))  # fmt: skip
    if len(parts) < 2:
        return parts[0] if parts else ""
    return say("{first} and {last}", first=parts[:-1], last=parts[-1])


@dataclass(frozen=True)
class Counts:
    abstract_words: int
    main_text_words: int
    total_words: int
    sections: tuple[str, ...]
    tables: int
    figures: int
    #: What the main text's count left out, in the order the text holds it (`Apart`).
    left_out: tuple[LeftOut, ...] = ()


def measure(text: str, abstract_title: str | None = None, *,
            printed: Mapping[str, str] | None = None,
            apart: Apart | None = None) -> Counts:  # fmt: skip
    """Counts over manuscript source, before bindings are substituted. `abstract_title` is
    what a journal profile calls the abstract where it is not "Abstract"; `printed` gives
    each value's printed form by its name, where the caller has loaded the results; `apart`
    what the main text's count leaves out, as the journal's profile says it (`Apart`; with
    none, the statements the code names and the Keywords).

    A pointer counts the two words it prints, and a value the words of its printed form, or
    one word where `printed` does not give it (`count_words`). The AI-use statement the
    build writes is not one word: G4's text has it as it prints (`statement.printed_in`).

    A section the count leaves out goes with its subsections, and is said in `left_out`.
    Inside the Abstract nothing is left out: a box or the Keywords written under its heading
    count as the Abstract's, as before.
    """
    apart = Apart() if apart is None else apart
    # The front matter goes before the split. `split_sections` trims the text before the
    # first heading, which takes the newline after the closing `---` with it, and without
    # that newline `count_words` no longer recognised the block: every word of the YAML,
    # keys included, counted as main text.
    unfronted = without_front_matter(text)
    # A reference list under a line that is no heading, `**References**`, is not counted, as
    # the list under `# References` is not. Its characters are made NULs, which count no
    # word: not spaces, which would make a line blank and a `#` line under it a heading. Its
    # spaces stay spaces, so that a blank line stays blank and a heading under it one. The
    # words are counted in the text so blanked, `counted`; the tables and figures in the
    # text as it is, so that a display item's binding is never lost with a list.
    counted = unfronted
    for start, end in unmarked_reference_lists(unfronted):
        counted = counted[:start] + re.sub(r"\S", NUL, counted[start:end]) + counted[end:]
    sections = split_sections(counted)
    span = _body_span(sections, abstract_title, apart)
    abstract = main = 0
    # Each section counts where its enclosing sections put it. Judged by its own title
    # alone, `## Background` under `# Abstract` was main text, so a structured abstract
    # written with headings escaped the abstract's limit. `owners` beside it: the part left
    # out each section of the chain is in, by its place in `left`, or None.
    chain: list[Section] = []
    owners: list[int | None] = []
    left: list[LeftOut] = []
    for place, section in enumerate(sections):
        while chain and chain[-1].level >= section.level:
            chain.pop()
            owners.pop()
        owner = owners[-1] if owners else None
        at_top = all(s.level == 0 for s in chain) and (
            span is None or not span[0] < place < span[1])
        chain.append(section)
        owners.append(None)
        if any(s.is_references for s in chain):
            continue
        words = count_words(section.body, printed)
        if section.names_abstract(abstract_title):
            abstract += words
            continue
        whole = words + count_words(section.title, printed)
        if any(s.names_abstract(abstract_title) for s in chain):
            abstract += whole
            continue
        if owner is None and section.level:
            line = heading_line(section.title, section.level)
            group = apart.group_of(section.title, line, at_top=at_top)
            if group is not None:
                owner = len(left)
                left.append(LeftOut(group, section.title, 0))
        if owner is None:
            main += whole
        else:
            owners[-1] = owner
            left[owner] = replace(left[owner], words=left[owner].words + whole)
    return Counts(
        abstract_words=abstract,
        main_text_words=main,
        total_words=abstract + main,
        left_out=tuple(left),
        sections=tuple(s.title for s in sections if s.title),
        tables=len(re.findall(r"\{\{table\.[a-z0-9_.]+\}\}", unfronted)),
        # A figure placed by hand counts as one a binding places: pandoc numbers both.
        figures=len(re.findall(r"\{\{figure\.[a-z0-9_.]+\}\}", unfronted))
        + _figures_placed(unfronted),
    )
