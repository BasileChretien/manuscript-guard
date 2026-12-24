"""A PDF manuscript read as text, for `audit` and `compare` (DESIGN.md, "A PDF manuscript").

A referee is mostly sent a PDF. Its text is read as `proof` reads a proof (`proof.reading`):
by `pdftotext`, in UTF-8, with what every page repeats taken out (the running head and foot,
the page's number, and the line numbers a manuscript prints in its margin). `pdftotext` reads
a page in two orders, the order of its layout and the order the PDF draws its text in
(`-raw`), and one is kept. Where the `pdftotext` is poppler's and its drawing order holds
fewer than 95% of the layout order's words (`DRAWN_WORDS`), it is the layout order; otherwise
the one in which the line numbers the PDF prints in its margin are read; then, under poppler,
the drawing order; then the one that gives more lines, then the layout order. Xpdf's layout
order gives a paragraph a line, and its drawing order a line a line; poppler's layout order
sets the margin's numbers apart as a column, which is dropped, and its drawing order keeps
each in front of its line. Poppler's layout order also sets a column's lines in an order of
its own, on two columns a numbered reference list's first entry after lines of the column
before, so that the entries are not told apart; its drawing order reads a page as Xpdf's does,
the order every run of the real-paper corpus was measured in (Basile, 2026-12-16: of the 200
papers of the reading measure, the lists whose entries were told apart were 179 in poppler's
drawing order, 178 by Xpdf, and 119 in the order poppler's reading kept before, the layout
order on 102 papers). Where a PDF sets its words apart by where it draws them rather than by a
space, poppler's drawing order runs them together, and holds fewer words than the layout
order, which is then kept, even where the margin's numbers are read in the drawing order
alone; a word is counted where it holds a letter, so that numbers left in a reading count for
nothing (review of #1131). Without `pdftotext` a PDF is not read: pypdf is no dependency of
the tool, and a PDF read some other way would not be read as described here.

What is kept is the text, a line of the PDF to a line, and where each line stands: its page,
its line counted down that page's text as read (the running head and the page's number left
out), and the number the PDF prints beside it, where it prints one. Every place the audit
and `compare` give in a PDF is that page and line. For G6 and G14 of `audit` alone, the
lines are rebuilt into paragraphs from where poppler sets each word (`read_paragraphs`,
`auditing.pdf_layout`), and their findings' lines are counted down the page in reading
order, left column first.

A PDF marks no heading. A line is read as one only where it holds a section's name and
nothing else, numbered or not ("Methods", "2. Results", "REFERENCES"), from the closed list
`HEADINGS`, its first letter a capital; the singular "Result" only numbered
(`NUMBERED_ONLY`). A structured abstract's own headings set on lines
of their own are its, up to an Introduction or to where the order of its parts starts
again (`text.section_names.section_levels`). Where one name stands on two such lines otherwise,
which section is the paper's is not read, and the PDF's sections are not used to place its
lines (`PdfText.placed`); the reference list is still found by its heading.

A run-in "Keywords:" under the Abstract's own words ends the Abstract, as it ends a Word
paper's (`text.docx_abstract`; Basile, 2026-11-15): the line that opens on the label and goes
on, "Keywords: falls; older adults", where words stand before it under the Abstract's heading
and after it before the next (`keywords_line`). The label is a heading of its own, "Keywords",
and the rest of its line the keywords; with no words after it, it is no heading and ends the
Abstract all the same (window C of the real-paper corpus, row 8). So does a line under the
Abstract that holds a summary of the paper's name alone, "Highlights", "Author summary",
"Significance" (`text.section_names.PAPER_SUMMARIES`), as a heading named so ends a Word
paper's (Basile, 2026-12-16): it is a heading, and what stands under it is the summary's
(`_summary`). A structured abstract's parts end at it, as at an Introduction; it is read
only under the last of them, and one among them is the text (round 1 of #1126).

Two lines are headings besides, each only where the names read nothing (Basile, 2026-11-15,
decisions 22 and 23, after the real-paper corpus; round 1 of #686). Where no line names the
Abstract, the first line before the first heading that opens on the Abstract's run-in label
and goes on, "Abstract: The second generation...", as MDPI's layout sets it, and not on a
count of words, "Abstract: 248 words": the label is the Abstract's heading and the rest of
the line its first text, and it runs to the next heading as an Abstract read from its lines
does (`section_levels`), as a Word paper's run-in label does (`text.docx_abstract`). And
where the names cannot be placed alone, a line after the Abstract that opens on a study's
number and a colon, "Experiment 1: Modulating prior knowledge", "Study II: A replication"
(`study_title`), with a name after it before the next: a multi-study paper's heading over
the sections each study repeats, one level above the names after it, up to the next such
line or to the end of the paper.

Where no line names the reference list alone, the first line that opens on its name with a
capital and goes on, "References for the supplementary tables", with no stop, colon,
semicolon or comma at its end and eight words at most, and whose next line opens an entry, is
the list's heading, under the name it opens on (`_list_named`; a paper reviewed on
2026-12-16). The same line repeated at the next page's top is no second heading, and so text
of the list. A PDF's list ends before the first page after the last one on which a line of
it opens an entry (`audit.pdf_spans`): a figure set alone on the page after the list is the
paper's, not the list's.

A PDF's tables are lines of text, not rows of cells: their numbers are read as the text's,
and no table is read as one. What a PDF keeps besides its text is not a Word file's: the
Author field of its Info dictionary is read through `pdfinfo` where it is installed
(`author`), and nothing else (DESIGN.md, Known gaps).
"""

from __future__ import annotations

import hashlib
import math
import os
import re
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard import pdf_program
from manuscript_guard.findings import cut
from manuscript_guard.said import say
from manuscript_guard.text.section_names import (
    ABSTRACT_PARTS,
    SECTION_NAMES,
    abstract_end,
    keywords_end,
    names_abstract,
    names_introduction,
    names_statement,
    run_in_abstract,
    run_in_keywords,
    section_levels,
    section_name_alone,
    summary_name_alone,
)

SUFFIX = ".pdf"
#: The longest `pdfinfo` is waited for.
PDFINFO_SECONDS = 30

#: A line repeated at the pages' edges is a running one where it stands there on this share of
#: the pages, and on this many at least (`PdfText.repeated`).
REPEATED_SHARE = 0.5
REPEATED_PAGES = 3
#: A run of digits, read alike in a repeated line: the page's number in a running head,
#: "QXH Journal | Page 3 of 12" (Basile, 2026-11-16, round 3 of #699).
_DIGITS = re.compile(r"\d+")

#: The names a line of a PDF is read as a heading by, standing alone, in any case: the same
#: as a Word paragraph wholly in bold is read by in a document with no heading style.
HEADINGS = SECTION_NAMES

#: What is said where a PDF cannot be read here because no pdftotext is installed
#: (`not_readable`), `fix` being what to do (`pdf_program.fix`).
NO_PDFTOTEXT = "{name} is a PDF, and a PDF is read by pdftotext, which is not installed here: {fix}"


def not_readable(name: str) -> str:
    """What is said where no pdftotext here reads a PDF: none is installed (`NO_PDFTOTEXT`),
    or each one found and what it did when asked to read one (`pdf_program.unusable`)."""
    found = pdf_program.choice()
    if not found.tried and not os.environ.get(pdf_program.POPPLER, "").strip():
        return NO_PDFTOTEXT.format(name=name, fix=pdf_program.fix())
    return f"{name} is a PDF, and {pdf_program.unusable(found)}"


class UnreadablePdf(ValueError):
    """A PDF that cannot be read here, or holds no text. The message says why."""


#: What is said where a PDF's headings cannot be placed (`PdfText.placed`).
UNPLACED = say(
    "a section's name stands alone on two lines or more, or a structured abstract's headings "
    "stand on lines of their own with no Introduction after them and their order never starting "
    "again, so which section is the paper's is not read")


@dataclass(frozen=True)
class Place:
    """Where a line of a PDF's text stands: its page, from 1; its line counted down that
    page's text as read, from 1; and the number the PDF prints in front of it, where it prints
    one there (a number counted on between two the PDF prints is not given)."""

    page: int
    line: int
    printed: int | None = None

    def said(self) -> str:
        """"page 3, line 12", and "(numbered 145)" where the PDF numbers the line."""
        return say(
            "page {page}, line {line}"
            if self.printed is None
            else "page {page}, line {line} (numbered {printed})",
            page=self.page,
            line=self.line,
            printed=self.printed,
        )

    def as_dict(self) -> dict:
        return {"page": self.page, "line": self.line, "printed_line": self.printed}


@dataclass(frozen=True)
class PdfText:
    """One PDF read: who read it, how many pages, its text a line of the PDF to a line, where
    each of those lines stands, and its headings, each `(line, title)`, lines from 1."""

    path: Path
    reader: str
    pages: int
    text: str
    places: tuple[Place, ...]
    headings: tuple[tuple[int, str], ...] = ()
    #: What was taken out as what every page repeats.
    furniture: tuple[str, ...] = ()
    #: Whether the PDF prints line numbers that were read.
    numbered: bool = False
    #: Each running head and foot taken out, `(page, "head" or "foot", text)`: the blinding
    #: check reads them (`auditing.journal._pdf_places`).
    running: tuple[tuple[int, str, str], ...] = ()
    #: The lines, from 1, of the headings that are a run-in label, the Abstract's or the
    #: keywords', the rest of the line its first text (`headings_of`).
    run_in: frozenset[int] = frozenset()
    #: For lines rebuilt into paragraphs (`auditing.pdf_layout`, `read_paragraphs`), each in
    #: the order G6 and G14 read them: the paragraph each line is of; the display it is of, an
    #: index into `displays`, or None in the text; each display's kind, "figure" or "table";
    #: and each line with its superscript citations bracketed, "shown[2-4]", which G6 reads.
    #: Empty for the lines as `pdftotext` reads them (`read_pdf`).
    paragraphs: tuple[int, ...] = ()
    of_display: tuple[int | None, ...] = ()
    displays: tuple[str, ...] = ()
    cited: tuple[str, ...] = ()
    #: Each block taken out as the publisher's matter, its lines: neither G6 nor G14 reads
    #: it. `labelled` of them were taken by the label they open on (`pdf_layout._by_label`),
    #: the rest are the first page's sidebar (`pdf_layout._sidebar`).
    taken: tuple[str, ...] = ()
    labelled: int = 0

    def place(self, line: int | None) -> Place | None:
        """Where line `line` of the text stands, None for no line or one not in it."""
        if line is None or not 0 < line <= len(self.places):
            return None
        return self.places[line - 1]

    def said(self, line: int | None) -> str:
        """Where line `line` stands, in words; "line N" where it is not a line of the text."""
        place = self.place(line)
        return place.said() if place is not None else say("line {line}", line=line)

    def stretch(self, first: int, last: int) -> str:
        """Lines `first` to `last` of the text, in words: "page 5, line 3 to page 6, line 9"."""
        start, end = self.place(first), self.place(last)
        if start is None or end is None:
            return say("lines {first}-{last}", first=first, last=last)
        if (start.page, start.line) == (end.page, end.line):
            return say("page {page}, line {line}", page=start.page, line=start.line)
        if start.page == end.page:
            return say("page {page}, lines {first}-{last}", page=start.page, first=start.line,
                       last=end.line)  # fmt: skip
        return say("page {page}, line {line} to page {last_page}, line {last_line}",
                   page=start.page, line=start.line, last_page=end.page,
                   last_line=end.line)  # fmt: skip

    @property
    def repeated(self) -> frozenset[int]:
        """The lines of the text, from 1, that stand where a running head or foot does and
        were not taken out with them (`proof.reading`, which takes out a line of one shape,
        digits aside, alone on its page and on one side of the pages): each line whose words,
        its spaces made one and each run of digits read alike, "QXH 2" as "QXH 3", stand among
        the first or the last lines of a page (`proof.reading._edge`) on half the pages or
        more, and on three at least; never a line with a caption's shape
        (`reference_lists.is_no_entry`), "Figure S1. ROC of the GBM model, fold 1", which each
        page's figure has its own of (round 3 of #699). G14 asks no definition of a short form
        there (Basile, 2026-11-16, decision 28)."""
        from manuscript_guard.proof.reading import _edge
        from manuscript_guard.text.reference_lists import is_no_entry

        pages: dict[int, list[int]] = {}
        for line, place in enumerate(self.places, 1):
            pages.setdefault(place.page, []).append(line)
        texts = self.text.split("\n")
        on: dict[str, set[int]] = {}
        at: dict[str, list[int]] = {}
        for page, lines in pages.items():
            for index, line in enumerate(lines):
                words = _DIGITS.sub("#", " ".join(texts[line - 1].split()))
                if words and _edge(index, lines) and not is_no_entry(texts[line - 1]):
                    on.setdefault(words, set()).add(page)
                    at.setdefault(words, []).append(line)
        least = max(REPEATED_PAGES, math.ceil(REPEATED_SHARE * self.pages))
        return frozenset(line for words, seen in on.items() if len(seen) >= least
                         for line in at[words])  # fmt: skip

    @property
    def heading_lines(self) -> frozenset[int]:
        """The lines of its headings, from 0, as `audit.bibliography_spans` takes them."""
        return frozenset(line - 1 for line, _title in self.headings)

    @property
    def placed(self) -> tuple[tuple[int, str, int], ...] | None:
        """Each heading `(line, title, level)`, where the headings can be placed exactly; else
        None (`UNPLACED`). A structured abstract's headings, on lines of their own, are the
        Abstract's, level 2, where the heading after the Abstract's is one of
        `ABSTRACT_PARTS`: they run to an Introduction, or to where the order of its parts
        starts again, an "Abbreviations" among them (DESIGN.md, Known gaps). With neither
        after them, where they end is not read, unless words stand under the Abstract's own
        heading: then it is one paragraph or more, and the heading after it the main text's. A
        name on two lines among the rest is not placed either
        (`text.section_names.section_levels`, which reads a Word document's bold titles the
        same way)."""
        lines = self.text.split("\n")
        worded = _worded(lines, self.headings, self.run_in)
        ended = _ended(lines, self.headings, self.run_in)
        levels = _levels([title for _line, title in self.headings], worded, ended)
        if levels is None:
            return None
        placed = zip(self.headings, levels, strict=True)
        return tuple((line, title, level) for (line, title), level in placed)


def described(pdf: PdfText) -> str:
    """What read a PDF and how its places are given, for the report's notes."""
    pages = (say("{count} page", count=pdf.pages) if pdf.pages == 1
             else say("{count} pages", count=pdf.pages))  # fmt: skip
    order = (say("in reading order, left column first") if pdf.paragraphs
             else say("as read"))  # fmt: skip
    return say("{file}: read by {reader}, {pages}; each place is a page and a line counted "
               "down that page's text {order}, its running head and page number left out "
               "and, where the PDF prints a line's number, that number" if pdf.numbered else
               "{file}: read by {reader}, {pages}; each place is a page and a line counted "
               "down that page's text {order}, its running head and page number left out",
               file=pdf.path.name, reader=pdf.reader, pages=pages, order=order)  # fmt: skip


def is_pdf(path: Path) -> bool:
    return path.suffix.lower() == SUFFIX


def can_read() -> bool:
    """Whether a PDF can be read here: a `pdftotext` is chosen (`pdf_program`)."""
    return pdf_program.program() is not None


#: The names a line of a PDF is a heading by only after a section's number, "3. Result", "3
#: Result", "III. Result": the singular alone on a line is as often a table's column header,
#: which poppler's layout order sets on a line of its own (round 1 of #687: two such lines,
#: or one beside "3. Result", left a PDF unplaced, and one in the Discussion opened a
#: Results there). A Word paper's typed "Result:" is a title (`text.docx`).
NUMBERED_ONLY = frozenset({"result"})
#: A section's number in front of a line's words, as `section_name_alone` takes one off.
_SECTION_NUMBER = re.compile(r"(?:\d{1,2}(?:\.\d{1,2})*\.?|[IVX]{1,5}\.)\s")


def heading_title(line: str) -> str | None:
    """The section's name a line of a PDF holds alone, its number taken off, or None: the
    whole line, less a number in front and a colon or a stop after, is one of `HEADINGS`,
    and its first letter is a capital (`text.section_names.section_name_alone`); one of
    `NUMBERED_ONLY` only with a number in front."""
    title = section_name_alone(line)
    if title is not None and " ".join(title.casefold().split()) in NUMBERED_ONLY:
        return title if _SECTION_NUMBER.match(" ".join(line.split())) else None
    return title


#: A line that opens on a study's number, Arabic or Roman, and a colon: "Experiment 1:
#: Modulating prior knowledge", "Study II: A replication", "EXPERIMENT 3:" (Basile,
#: 2026-11-15, decision 23, after pdf-psych-A2 of the real-paper corpus, whose four
#: experiments each have a "Method" and a "Results and Discussion"). Not "Experiment 3 (n =
#: 99) confirmed this", nor "Experiment 1. In addition", which are its prose.
_STUDY = re.compile(r"(?:Experiment|EXPERIMENT|Study|STUDY) (?:\d{1,2}|[IVX]{1,5}):")


def study_title(line: str) -> str | None:
    """The line, its spaces as one, where it opens on a study's number and a colon
    (`_STUDY`): a multi-study paper's heading over its study's sections; else None."""
    text = " ".join(line.split())
    return text if _STUDY.match(text) else None


def _opens_on_a_word(rest: str) -> bool:
    """Whether the rest of a line after the Abstract's run-in label opens on a sentence's
    word, a capital letter first: "The second generation...". Not a title page's counts,
    "248 words; Main text: 3,512 words", "(248 words)", "word count 248", which open on a
    digit, a bracket or a word in lower case. The count rule failed twice, and Basile chose
    this exact one (2026-11-15, round 4 of #686): an Abstract that opens on a number, "412
    patients were followed", is then no run-in label's (DESIGN.md, Known gaps)."""
    return rest[:1].isalpha() and rest[:1].isupper()


def headings_of(texts: Sequence[str]) -> tuple[tuple[tuple[int, str], ...], frozenset[int]]:
    """The headings of a PDF's lines, each `(line, title)`, lines from 1, and the lines of
    those that are a run-in label: each line that holds a section's name alone
    (`heading_title`); the Abstract's run-in label, where none of them names the Abstract
    (`_run_in`); the first line under the Abstract's last heading that holds a summary of the
    paper's name alone (`_summary`); the keywords' run-in label that ends the Abstract's words
    (`_keywords`); the reference list's heading where a line opens on the list's name and
    goes on, and none names it alone (`_list_named`); and the studies' own headings, where the
    paper's names cannot be placed without them (`_studies`). Each new shape is read only
    where the names read nothing, as a Word paper's run-in label is read where no heading
    names the Abstract (Basile, 2026-11-15, decisions 22 and 23, after the real-paper corpus;
    round 1 of #686)."""
    named = [(at, title) for at, text in enumerate(texts, 1)
             if (title := heading_title(text)) is not None]  # fmt: skip
    label = _run_in(texts, named)
    run_in = frozenset({label[0]} if label is not None else ())
    if label is not None:
        named = sorted([*named, label])
    # The summary first: a box of highlights after the keywords ends the Abstract all the
    # same, as a heading named so does in a Word paper.
    summary = _summary(texts, named, run_in)
    if summary is not None:
        named = sorted([*named, summary])
    keywords = _keywords(texts, named, run_in)
    if keywords is not None:
        named, run_in = sorted([*named, keywords]), run_in | {keywords[0]}
    listed = _list_named(texts, named)
    if listed is not None:
        named = sorted([*named, listed])
    return tuple(_studies(texts, named, run_in)), run_in


def keywords_line(texts: Sequence[str], start: int, end: int) -> int | None:
    """The line, from 1, from `start` up to `end`, not included, the words under a heading,
    on which a run-in "Keywords:" ends them (`section_names.keywords_end`), as a Word
    paper's paragraph is read (`text.docx.keywords_line`): the first that opens on the label
    and goes on (`run_in_keywords`), where words stand before it; None where none does. A
    PDF has no table's cell or numbered list, so every line is one a title can be typed as."""
    span = range(start, end)
    found = keywords_end([bool(texts[k - 1].strip()) for k in span],
                         [run_in_keywords(texts[k - 1]) is not None for k in span])  # fmt: skip
    return None if found is None else span[found]


def _under(headings: Sequence[tuple[int, str]], run_in: frozenset[int],
           count: int) -> list[tuple[int, int]]:  # fmt: skip
    """Where the words under each heading run, `(start, end)`, lines from 1 and `end` not
    included: from the line after it, or from its own line where it is a run-in label, to
    the next heading, or to the end of the `count` lines."""
    starts = [line for line, _title in headings]
    ends = [*starts[1:], count + 1] if starts else []
    return [(start if start in run_in else start + 1, end)
            for start, end in zip(starts, ends, strict=True)]  # fmt: skip


def _keywords(texts: Sequence[str], named: list[tuple[int, str]],
              run_in: frozenset[int]) -> tuple[int, str] | None:  # fmt: skip
    """The heading a run-in "Keywords:" under the Abstract's own words is read as, as a Word
    paper's is (`text.docx_abstract._keywords`): where it ends them (`keywords_line`) and
    words stand after it before the next heading, `(line, label)`, the label as typed less
    its colon, "Keywords", "KEYWORDS", "Key words". None where none does, or no heading
    names the Abstract (window C of the real-paper corpus, row 8)."""
    at = next((index for index, (_line, title) in enumerate(named) if names_abstract(title)),
              None)  # fmt: skip
    if at is None:
        return None
    start, end = _under(named, run_in, len(texts))[at]
    found = keywords_line(texts, start, end)
    if found is None or not any(texts[k - 1].strip() for k in range(found + 1, end)):
        return None
    label = run_in_keywords(texts[found - 1])
    return None if label is None else (found, label.rstrip(" :"))


def _summary(texts: Sequence[str], named: list[tuple[int, str]],
             run_in: frozenset[int]) -> tuple[int, str] | None:  # fmt: skip
    """The heading that ends the Abstract at a summary of the paper: the first line under the
    Abstract's last heading, its own or its run-in label where it has no parts, else its
    last part's, before the heading the Abstract ends at, that holds a summary's name alone
    (`summary_name_alone`), "Highlights", "Author summary", "Significance", `(line, name)`;
    as a heading named so ends a Word paper's Abstract (Basile, 2026-12-16, after a paper
    reviewed that day, whose Abstract ran on through its box of highlights, a number of
    which was matched in the Results). None where none does, where no heading names the
    Abstract, or where it ends is not read; a summary before the Abstract, or after it, is
    no heading, and one after the first is the first's. A run-in "Keywords:" ends the
    Abstract at the next heading (`_ended`), so a summary after the keywords is one too.

    A summary set among a structured Abstract's parts, or between its heading and its first
    part, is the text, as before: as a heading it would end the parts there
    (`text.section_names.abstract_end`), and the parts after it, at the main text's level,
    would leave the paper's names unplaced (round 1 of #1126)."""
    first = next((at for at, (_line, title) in enumerate(named) if names_abstract(title)),
                 None)  # fmt: skip
    if first is None:
        return None
    lines = list(texts)
    end = abstract_end([title for _line, title in named[first:]],
                       _worded(lines, named, run_in)[first:],
                       _ended(lines, named, run_in)[first:])  # fmt: skip
    if end is None:
        return None
    stop = named[first + end][0] if first + end < len(named) else len(lines) + 1
    return next(((at, title) for at in range(named[first + end - 1][0] + 1, stop)
                 if (title := summary_name_alone(lines[at - 1])) is not None), None)  # fmt: skip


def _ended(lines: list[str], headings: Sequence[tuple[int, str]],
           run_in: frozenset[int]) -> list[bool]:  # fmt: skip
    """For each heading, whether a run-in "Keywords:" ends the words under it
    (`keywords_line`): under the Abstract's own heading it ends the Abstract, though no
    words stand after it to make it a heading (`section_names.section_levels`)."""
    return [keywords_line(lines, start, end) is not None
            for start, end in _under(headings, run_in, len(lines))]  # fmt: skip


def _run_in(texts: Sequence[str], named: list[tuple[int, str]]) -> tuple[int, str] | None:
    """The first line before the first heading that opens on the Abstract's run-in label and
    goes on (`text.section_names.run_in_abstract`) with a word (`_opens_on_a_word`), with its
    label less the colon or the stop as its title, the rest of the line the Abstract's
    (decision 22, after pdf-socio-B1). Not where a heading names the Abstract, nor after the
    first heading, where a reference or a quotation opens so."""
    if any(names_abstract(title) for _at, title in named):
        return None
    first = named[0][0] if named else len(texts) + 1
    for at, text in enumerate(texts[: first - 1], 1):
        label = run_in_abstract(text)
        if label is not None and _opens_on_a_word(after_label(text)):
            return at, label.rstrip(" :.")
    return None


#: The most words of a line read as a reference list's heading that goes on after the list's
#: name, "References for the supplementary tables" (`_list_named`).
LIST_TITLE_WORDS = 8
#: The word a reference list's heading goes on with after the list's name: one that opens on
#: a letter, "for", or a letter in brackets, "(continued)"; not an entry's number, "1.",
#: "[1]", which is the list's first entry run in after its name.
_GOES_ON = re.compile(r"\(?[^\W\d_]")


def _list_named(texts: Sequence[str],
                named: list[tuple[int, str]]) -> tuple[int, str] | None:  # fmt: skip
    """The heading of a reference list whose name a line opens on and goes on after,
    "References for the supplementary tables", as `(line, name)`, the name its title, as a
    heading that holds it alone has it (a paper reviewed on 2026-12-16: its supplement's list
    under such a heading was read as its text, some 38 authors' initials asked as short forms,
    and no list was found). Only where no heading names a reference list, as the Abstract's
    run-in label is read only where none names the Abstract (`_run_in`): the first line that
    is such a title (`list_title`) and whose next line opens an entry (`_entry_follows`).
    None where no line is."""
    from manuscript_guard.text.sections import Section

    if any(Section(title, 1, "", 0).is_references for _at, title in named):
        return None
    return next(((at, name) for at, text in enumerate(texts, 1)
                 if (name := list_title(text)) is not None and _entry_follows(texts, at)),
                None)  # fmt: skip


#: What a line that leads into what follows ends with, and a title does not.
_LEADS_ON = (".", ":", ";", ",")


def list_title(text: str) -> str | None:
    """The reference list's name a line opens on as a title that goes on after it,
    "References for the supplementary tables" → "References": a line of `LIST_TITLE_WORDS`
    words or fewer, with no stop, colon, semicolon or comma at its end (`_LEADS_ON`), that
    opens on a reference list's name with a capital (`heading_title`,
    `text.sections.Section.is_references`) and goes on with a word (`_GOES_ON`). None where
    the line is no such title."""
    from manuscript_guard.text.sections import Section

    words = text.split()
    if not 1 < len(words) <= LIST_TITLE_WORDS or words[-1].endswith(_LEADS_ON):
        return None
    return next((title for size in (3, 2, 1) if size < len(words)
                 and _GOES_ON.match(words[size])
                 and (title := heading_title(" ".join(words[:size]))) is not None
                 and Section(title, 1, "", 0).is_references), None)  # fmt: skip


def _entry_follows(texts: Sequence[str], at: int) -> bool:
    """Whether the line after line `at`, from 1, opens a reference list's entry: on an
    entry's number and a capital (`_NUMBERED_ENTRY`), or with an entry's shape
    (`audit.looks_like_reference`), alone or with the line after it."""
    from manuscript_guard.audit import looks_like_reference

    after = list(texts[at : at + 2])
    if not after:
        return False
    return bool(_NUMBERED_ENTRY.match(after[0]) or looks_like_reference(after[0])
                or looks_like_reference(" ".join(after)))  # fmt: skip


def _studies(texts: Sequence[str], named: list[tuple[int, str]],
             run_in: frozenset[int]) -> list[tuple[int, str]]:  # fmt: skip
    """`named` with the lines that open on a study's number and a colon (`study_title`)
    among them, where the names cannot be placed without them and can with them (decision
    23, after pdf-psych-A2): each after the Abstract's end (`_abstract_ends`), with a name
    after it before the next such line that is no back matter's (`_back_matter`). Else
    `named`, so a paper the names place is placed as they place it, and a study listed in its
    Abstract or a summary row is no heading (rounds 1 and 2 of #686)."""
    lines = [(at, title) for at, text in enumerate(texts, 1)
             if (title := study_title(text)) is not None]  # fmt: skip
    if not lines:
        return named
    titles = [title for _at, title in named]
    worded = _worded(list(texts), named, run_in)
    if section_levels(titles, worded, _ended(list(texts), named, run_in)) is not None:
        return named
    after = _abstract_ends(texts, named, lines, run_in)
    if after is None:
        return named
    nexts = [at for at, _title in lines[1:]] + [len(texts) + 1]
    kept = [(at, title) for (at, title), until in zip(lines, nexts, strict=True)
            if at >= after and any(at < line < until and not _back_matter(name)
                                   for line, name in named)]  # fmt: skip
    if not kept:
        return named
    found = sorted([*named, *kept])
    if _levels([title for _at, title in found], _worded(list(texts), found, run_in),
               _ended(list(texts), found, run_in)) is None:  # fmt: skip
        return named
    return found


def _abstract_ends(texts: Sequence[str], named: list[tuple[int, str]],
                   studies: list[tuple[int, str]],
                   run_in: frozenset[int]) -> int | None:  # fmt: skip
    """The line of the first heading after the Abstract's that is no part of it, 0 where no
    heading names the Abstract; None where it ends is not read, or it runs to the end. Where
    the names alone end the Abstract at a name no Abstract holds among its parts, an
    Introduction, it ends there, and so it does at a Background after an Abstract with words
    under it; a study's line before it is the Abstract's. Else the first study's line after
    the Abstract's ends its parts: over the names alone, an APA paper's Abstract with no
    Introduction ran to its second study's "Method" (rounds 2 and 3 of #686). A run-in
    "Keywords:" under the Abstract's own heading ends it at the next heading, as it does
    where `PdfText.placed` places the names (`_ended`)."""
    first = next((at for at, (_line, title) in enumerate(named) if names_abstract(title)),
                 None)  # fmt: skip
    if first is None:
        return 0
    worded = _worded(list(texts), named, run_in)
    ended = _ended(list(texts), named, run_in)
    titles = [title for _line, title in named]
    end = abstract_end(titles[first:], worded[first:], ended[first:])
    if end is not None and first + end < len(named) and (
            ended[first] or _no_part(titles[first + end])):  # fmt: skip
        return named[first + end][0]
    if worded[first] and first + 1 < len(named) and names_introduction(titles[first + 1]):
        return named[first + 1][0]
    study = next((line for line, _title in studies if line > named[first][0]), None)
    if study is None:
        return None
    before = [one for one in named[first:] if one[0] < study]
    levels = _prefix_levels([title for _line, title in before],
                            _worded(list(texts), [*before, (study, "")], run_in)[:-1],
                            _ended(list(texts), [*before, (study, "")], run_in)[:-1])
    if levels is None:
        return None
    return next((line for (line, _title), level in list(zip(before, levels, strict=True))[1:]
                 if level == 1), study)


def _no_part(title: str) -> bool:
    """Whether a name is none an Abstract holds among its parts (`ABSTRACT_PARTS`)."""
    return " ".join(title.casefold().split()) not in ABSTRACT_PARTS


def _prefix_levels(titles: list[str], worded: list[bool],
                   ended: list[bool] | None = None) -> tuple[int, ...] | None:  # fmt: skip
    """The levels of the names before a study's first line, as `section_levels` places them;
    where it places none and none of them is an Introduction, as it would with one after
    them: a study's line ends a structured Abstract's parts (round 3 of #686)."""
    levels = section_levels(titles, worded, ended)
    keys = [" ".join(title.casefold().split()) for title in titles]
    if levels is not None or "introduction" in keys:
        return levels
    closed = section_levels([*titles, "Introduction"], [*worded, False],
                            None if ended is None else [*ended, False])
    return None if closed is None else closed[:-1]


def _back_matter(title: str) -> bool:
    """Whether a heading names the reference list or a statement of the back matter,
    "Acknowledgements", "Funding", "Author contributions" (`section_names.names_statement`):
    a summary row before them alone is no study's heading (round 2 of #686)."""
    from manuscript_guard.text.sections import Section

    return names_statement(title) or Section(title, 1, "", 0).is_references


def _worded(lines: list[str], headings: Sequence[tuple[int, str]],
            run_in: frozenset[int]) -> list[bool]:  # fmt: skip
    """For each heading, whether words stand under it before the next: a run-in label has
    them on its own line."""
    starts = [line for line, _title in headings]
    # With no heading read there is none to place (corpus run of 2026-11-11, 2509.01351).
    ends = [*starts[1:], len(lines) + 1] if starts else []
    return [start in run_in or any(lines[k].strip() for k in range(start, end - 1))
            for start, end in zip(starts, ends, strict=True)]  # fmt: skip


def after_label(line: str) -> str:
    """The rest of a line that opens on a run-in label, the Abstract's first text or the
    keywords (`headings_of`); the line as it is where it opens on none."""
    label = run_in_abstract(line) or run_in_keywords(line)
    return line if label is None else line.lstrip()[len(label):].lstrip()


def _levels(titles: list[str], worded: list[bool],
            ended: list[bool] | None = None) -> tuple[int, ...] | None:  # fmt: skip
    """Each title's level, as `PdfText.placed` gives it: the titles before the first study's
    (`study_title`) as `section_levels` places them, `ended` saying for each whether a run-in
    "Keywords:" ends the words under it (`_ended`); each study's at level 1, and the names
    after it at level 2, up to the next study's or the end, none of them twice under it."""
    studies = [at for at, title in enumerate(titles) if study_title(title) is not None]
    first = studies[0] if studies else len(titles)
    levels = (_prefix_levels(titles[:first], worded[:first],
                             None if ended is None else ended[:first]) if studies
              else section_levels(titles, worded, ended))  # fmt: skip
    if levels is None:
        return None
    bounds = [*studies, len(titles)]
    for start, end in zip(bounds, bounds[1:], strict=False):
        names = [" ".join(title.casefold().split()) for title in titles[start + 1 : end]]
        if len(names) != len(set(names)):
            return None
        levels = (*levels, 1, *([2] * len(names)))
    return levels


_READ: dict[tuple[str, str], PdfText] = {}
#: How many PDFs read are kept: `compare` reads two versions, each in several places.
_KEPT = 8


def read_pdf(path: Path) -> PdfText:
    """`path` read (see the module's docstring). Raises `UnreadablePdf` with what to say. A
    file read once is not read again while it is unchanged: `audit` and `compare` read one
    version in several places, and each `pdftotext` is a process."""
    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise UnreadablePdf(f"{path.name} cannot be read: {exc.strerror or exc}") from None
    key = (str(path.resolve()), digest)
    if key not in _READ:
        while len(_READ) >= _KEPT:
            del _READ[next(iter(_READ))]
        _READ[key] = _read(path)
    return _READ[key]


def _pdftotext(path: Path, extra: list[str]) -> tuple[str | None, str]:
    """What `pdftotext` reads in one order, in UTF-8 and read as UTF-8, and "", or None and
    why it read nothing: it did not answer in time, or failed; an empty reading is "" and
    ""."""
    from manuscript_guard.proof.reading import PDFTOTEXT_SECONDS

    try:
        done = subprocess.run(
            [pdf_program.program() or pdf_program.NAME, *extra, "-enc", "UTF-8", str(path), "-"],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=PDFTOTEXT_SECONDS, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return None, f"pdftotext did not answer within {PDFTOTEXT_SECONDS} seconds"
    except (OSError, subprocess.SubprocessError) as exc:
        return None, f"pdftotext could not be run ({exc})"
    if done.returncode != 0:
        said = cut(" ".join((done.stderr or "").split()), 200)
        more = ": " + said if said else ""
        return None, f"pdftotext failed on it (exit {done.returncode}" + more + ")"
    return done.stdout or "", ""


def _read(path: Path) -> PdfText:
    from manuscript_guard.proof import reading

    if not can_read():
        raise UnreadablePdf(not_readable(path.name))
    family, version = pdf_program.identify(pdf_program.program() or pdf_program.NAME)
    name = pdf_program.Tried("", family, version, "").name
    found, failed = [], []
    for order, extra in (("layout order", []), ("drawing order", ["-raw"])):
        text, why = _pdftotext(path, extra)
        if text is None:
            failed.append(why)
            continue
        paged = reading._paged(f"{name}, {order}", text.split("\f"))
        if paged.lines:
            found.append((paged, text))
    if not found and failed:
        raise UnreadablePdf(f"{path.name} could not be read: {pdf_program.failing(failed[0])}")
    if not found:
        # A program that gives no text for any PDF, as one with no setup for its user may,
        # is said to be at fault rather than the PDF (`pdf_program.failing`).
        scanned = ("holds no text pdftotext can read: a PDF that is a scanned image cannot "
                   "be audited")
        said = pdf_program.failing(scanned)
        raise UnreadablePdf(f"{path.name} {scanned}" if said == scanned
                            else f"{path.name} could not be read: {said}")  # fmt: skip
    kept, text = _kept(found, family)
    return _text_of(path, kept, text)


def _kept(found: list, family: str) -> tuple:
    """The reading kept of those `found`, each `(paged, text)`: under poppler the layout order
    where its drawing order runs words together (`_preferred`), though the drawing order reads
    the margin's numbers, which poppler's layout order sets apart and drops (review of #1131);
    otherwise the one in which the margin's numbers are read, then the order `_preferred`
    gives, then the one with more lines, then the layout order, `max` keeping the first of
    those that tie."""
    order = _preferred(found, family)
    if order == "layout order":
        return next(one for one in found if one[0].reader.endswith(order))
    return max(found, key=lambda one: (
        one[0].numbered, bool(order) and one[0].reader.endswith(order), len(one[0].lines)))


#: The share of poppler's layout order's words that its drawing order must hold to be kept,
#: each counted where it holds a letter (`_words`). Where a PDF sets its words apart by where
#: it draws them rather than by a space, poppler's drawing order runs them together
#: ("Single-nucleusepigenomicprofiling") and so reads fewer words: 68% to 94% of the layout
#: order's on the five PDFs measured that do it, of the 200 papers of the reading measure and
#: the 55 PDFs of the real-paper corpus, and 97.5% or more on the 250 others (Basile,
#: 2026-12-16; counted where they hold a letter since the review of #1131).
DRAWN_WORDS = 0.95


def _preferred(found: list, family: str) -> str:
    """The order kept where both read the page: under poppler its drawing order, which reads
    a page as Xpdf's does (Basile, 2026-12-16), unless it holds fewer than `DRAWN_WORDS` of
    the layout order's words (`_words`), then the layout order; "" under any other program,
    whose two readings are told apart by the margin's numbers and their lines alone. A glued
    reading often has more lines, so the lines cannot decide it."""
    if family != "poppler":
        return ""
    words = {}
    for paged, _ in found:
        order = "drawing order" if paged.reader.endswith("drawing order") else "layout order"
        words[order] = _words(paged)
    drawn, laid = words.get("drawing order"), words.get("layout order")
    if drawn is not None and laid is not None and drawn < DRAWN_WORDS * laid:
        return "layout order"
    return "drawing order"


def _words(paged) -> int:
    """The words of a reading, on every page, each counted where it holds a letter: a number
    is no word a reading run together loses, and the margin's numbers, where they are not
    read as line numbers and stay in the text, would lift a reading run together over
    `DRAWN_WORDS` (review of #1131)."""
    return sum(any(char.isalpha() for char in word)
               for line in paged.lines for word in line.text.split())  # fmt: skip


def _text_of(path: Path, kept, raw: str) -> PdfText:
    """The text of the reading kept, each line placed. `raw` is what `pdftotext` gave, read
    again for two things `proof.reading` does not keep: whether the PDF printed a line's
    number in front of it (a number counted on between two printed ones is not shown as the
    PDF's), and on which page and at which edge each running head and foot stood."""
    from manuscript_guard.proof.reading import _lines

    pages = [_lines(page) for page in raw.split("\f")]
    places: list[Place] = []
    counted: dict[int, int] = {}
    for line in kept.lines:
        page = line.page or 1
        counted[page] = counted.get(page, 0) + 1
        typed = pages[page - 1] if page <= len(pages) else []
        printed = (line.number if kept.numbered and line.number is not None
                   and f"{line.number} {line.text}" in typed else None)  # fmt: skip
        places.append(Place(page, counted[page], printed))
    texts = [line.text for line in kept.lines]
    headings, run_in = headings_of(texts)
    taken = set(kept.furniture)
    running = tuple((index, "head" if at < len(lines) / 2 else "foot", text)
                    for index, lines in enumerate(pages, 1)
                    for at, text in enumerate(lines) if text in taken)  # fmt: skip
    return PdfText(path, kept.reader, kept.pages, "\n".join(texts), tuple(places), headings,
                   kept.furniture, kept.numbered, running, run_in)  # fmt: skip


_REBUILT: dict[tuple[str, str, str], PdfText | Exception] = {}


def read_paragraphs(path: Path) -> PdfText:
    """`path`'s lines rebuilt into paragraphs from where poppler sets each word
    (`auditing.pdf_layout`), in the order G6 and G14 read them, each placed by its page and
    its line counted down the page in reading order, left column first. Raises
    `pdf_layout.NotRebuilt` where they are not, Xpdf's pdftotext being the one found among
    the reasons, and `UnreadablePdf` where the file cannot be read. Read once while the
    file and the program are unchanged, as `read_pdf` reads."""
    from manuscript_guard.auditing import pdf_layout

    try:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as exc:
        raise UnreadablePdf(f"{path.name} cannot be read: {exc.strerror or exc}") from None
    key = (str(path.resolve()), digest, pdf_layout.program() or "")
    if key not in _REBUILT:
        while len(_REBUILT) >= _KEPT:
            del _REBUILT[next(iter(_REBUILT))]
        try:
            _REBUILT[key] = _of_layout(path, *pdf_layout.read_layout(path))
        except pdf_layout.NotRebuilt as exc:
            _REBUILT[key] = exc
    found = _REBUILT[key]
    if isinstance(found, Exception):
        raise found
    return found


def _of_layout(path: Path, layout, name: str) -> PdfText:
    """The `PdfText` of lines rebuilt (`pdf_layout.Layout`), its headings read on them as on
    the lines `pdftotext` reads (`headings_of`), the reference list's parts made one
    (`_references_together`)."""
    rows = _references_together(layout.rows)
    texts = [row.text for row in rows]
    headings, run_in = headings_of(texts)
    places = tuple(Place(row.page, row.line, row.printed) for row in rows)
    return PdfText(path, say("{program}, each word where it is set (-bbox-layout), the lines "
                             "rebuilt into paragraphs", program=name), layout.pages,
                   "\n".join(texts), places, headings,
                   layout.furniture, any(row.printed is not None for row in rows),
                   layout.running, run_in, paragraphs=tuple(row.paragraph for row in rows),
                   of_display=tuple(row.display for row in rows), displays=layout.displays,
                   cited=tuple(row.cited for row in rows), taken=layout.taken,
                   labelled=layout.labelled)  # fmt: skip


#: The title of the supplementary material's statement, which a journal sets among the
#: statements of its back matter: "Supplementary material", "Supplementary data".
_SUPPLEMENTARY_STATEMENT = re.compile(
    r"supplementary\s+(?:material|materials|data|information)\W*$", re.IGNORECASE)


def _references_together(rows: tuple) -> tuple:
    """The rows with each statement of the back matter that the reference list's entries
    stand on both sides of read before the list: a journal (Frontiers) that opens the list
    at the foot of the left column and sets the statements at the head of the right, the
    list going on under them. Each such statement, its heading (`heading_title`,
    `names_statement`, "Supplementary material") and every line under it up to the next
    heading or the list's next entry (`_opens_entry`), is put before the list's heading, so
    that the list is one section under its heading; a statement that ends with no stop, "at:
    https://...", leaves its paragraph open, and the entry that goes on with it stays with
    the list. Where no heading names the reference list, the rows as they are, and so a
    statement with the list's entries on one side of it alone, which stands after the list
    or before it (round 2 of the review of #802)."""
    from manuscript_guard.text.sections import Section

    titles = [heading_title(row.text) for row in rows]
    lists = [at for at, title in enumerate(titles)
             if title is not None and Section(title, 1, "", 0).is_references]  # fmt: skip
    if not lists:
        return rows
    first = lists[0]
    stated = [at for at in range(first + 1, len(rows)) if titles[at] is not None and (
        names_statement(titles[at]) or _SUPPLEMENTARY_STATEMENT.match(titles[at]))]
    if not stated:
        return rows
    entries = [at > first and titles[at] is None and _opens_entry(rows, at)
               for at in range(len(rows))]  # fmt: skip
    moved = []
    start = stated[0]
    while start < len(rows):
        if start not in stated:
            start += 1
            continue
        end = start + 1
        while end < len(rows) and titles[end] is None and not entries[end]:
            end += 1
        if any(entries[first:start]) and any(entries[end:]):
            moved.append((start, end))
        start = end
    if not moved:
        return rows
    statements = [at for start, end in moved for at in range(start, end)]
    taken = set(statements)
    order = [*range(first), *statements, *(at for at in range(first, len(rows))
                                         if at not in taken)]  # fmt: skip
    return tuple(rows[at] for at in order)


#: The most lines of one paragraph an entry of a reference list is read over, from its
#: first (`_opens_entry`).
ENTRY_LINES = 6
#: A line of the reference list that opens on an entry's number and a capital, "5. Olveda
#: RM", "[12] Smith J": an entry, whatever style follows, "J Infect Dis (1996) 174(1):163"
#: (Frontiers) among them.
_NUMBERED_ENTRY = re.compile(r"\s*(?:\[\d{1,3}\]|\d{1,3}\.)\s+[A-Z]")


def _opens_entry(rows: tuple, at: int) -> bool:
    """Whether the row at `at`, a line of a reference list, opens an entry of it: on an
    entry's number and a capital (`_NUMBERED_ENTRY`), or as the audit reads an entry
    (`audit.looks_like_reference`), alone or with the rows after it of its paragraph, up to
    `ENTRY_LINES` in all, which a numbered entry needs to reach its volume and pages."""
    from manuscript_guard.audit import looks_like_reference

    said = rows[at].text
    if _NUMBERED_ENTRY.match(said) or looks_like_reference(said):
        return True
    for after in range(at + 1, min(at + ENTRY_LINES, len(rows))):
        if rows[after].paragraph != rows[at].paragraph:
            return False
        said += " " + rows[after].text
        if looks_like_reference(said):
            return True
    return False


#: Where the name `author` gives was read.
AUTHOR_FIELD = say("the PDF's author (the Author of its Info dictionary, read by pdfinfo)")


def author(path: Path) -> tuple[str | None, str]:
    """The Author field of the PDF's Info dictionary as `pdfinfo` reads it ("" where it has
    none), with "", or None with why it was not read: no `pdfinfo`, or one that failed or
    took too long."""
    found = pdf_program.beside("pdfinfo")
    if found is None:
        return None, say("pdfinfo is not installed")
    try:
        done = subprocess.run(
            [found, "-enc", "UTF-8", str(path)], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=PDFINFO_SECONDS, check=False,
        )  # fmt: skip
    except subprocess.TimeoutExpired:
        return None, say("pdfinfo took more than {seconds} seconds", seconds=PDFINFO_SECONDS)
    except (OSError, subprocess.SubprocessError) as exc:
        return None, say("pdfinfo could not be run ({error})", error=str(exc))
    if done.returncode != 0:
        return None, say("pdfinfo could not read it")
    for line in (done.stdout or "").splitlines():
        found = re.match(r"Author:[ \t]*(.*)$", line)
        if found:
            return found.group(1).strip(), ""
    return "", ""


__all__ = [
    "ABSTRACT_PARTS",
    "AUTHOR_FIELD",
    "HEADINGS",
    "NO_PDFTOTEXT",
    "NUMBERED_ONLY",
    "UNPLACED",
    "PdfText",
    "Place",
    "UnreadablePdf",
    "after_label",
    "author",
    "can_read",
    "described",
    "heading_title",
    "headings_of",
    "is_pdf",
    "not_readable",
    "read_paragraphs",
    "read_pdf",
    "study_title",
]
