"""Where a paper's Abstract runs that no heading says "Abstract" alone over: G14's reading of
it, apart from the main text (Basile, 2026-11-29, "All three").

A journal's PDF may print the Abstract under no title, or a second one in another language
under a line the audit does not know for a heading; and a LaTeX paper may type its title as a
bold line. Each is found by a closed shape and by what ends it, and where nothing does, it is
read as the main text's, as it was. The headings of an Abstract beside the paper's own,
"Translational Abstract", "Resumen", are `text.section_names.names_other_abstract`'s.

G14 alone reads these. The audit's Abstract against the Results, and what G4 and a journal's
profile ask of the Abstract, keep to the section a heading names "Abstract".
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from manuscript_guard.text.section_names import ABSTRACT_PARTS, names_abstract, names_other_abstract
from manuscript_guard.text.section_names import plain as plain_title

if TYPE_CHECKING:
    from manuscript_guard.text.latex.structure import Source
    from manuscript_guard.text.sections import Heading

#: A line that opens on the keywords' label, as a PDF's text has one at its Abstract's foot:
#: alone, "KEYWORDS", or before a colon, a dash or the first keyword, none in a small letter
#: where nothing parts them: "Keywords Time series", and not "Keywords were searched".
_KEYWORDS_LABEL = re.compile(
    r"^[ \t]*(?:Key[ -]?[Ww]ords|KEY[ -]?WORDS|Index [Tt]erms|INDEX TERMS)"
    "(?:[ \\t]*$|[ \\t]?[:\N{EM DASH}\N{EN DASH}]|[ \\t]+[^\\sa-z])",
    re.MULTILINE,
)  # fmt: skip


def unnamed_end(
    hidden: str, headings: list[Heading], abstract_title: str | None
) -> int | None:
    """Where the Abstract ends that opens a PDF's text in which no heading names one (Basile,
    2026-11-29, "All three"): at its Introduction, its keywords among it, or at its keywords
    where no heading names the Introduction (`_ends_before`). A journal that prints the Abstract
    under no title has a heading over each section after it. None where a heading names one,
    and where neither ends it: there is no telling where the Abstract does."""
    if not headings or any(names_abstract(each.title, abstract_title)
                           or names_other_abstract(each.title) for each in headings):  # fmt: skip
        return None
    label = _KEYWORDS_LABEL.search(hidden)
    return _ends_before(headings, None if label is None else label.start())


#: The titles an Abstract's own parts have, its Introduction among them.
_PARTS = ABSTRACT_PARTS | {"introduction", "objective", "objectives", "aim", "aims"}


def _ends_before(headings: list[Heading], keywords: int | None) -> int | None:
    """Where the Abstract that opens a PDF's text under no heading ends: at the first
    Introduction after its `keywords`, where only an Abstract's own parts are headings before
    them; else at the first Introduction, where only those parts stand before it; else at its
    keywords, where no heading stands before them. None where none does."""
    titled = [(each.start, plain_title(each.title).rstrip(" .:").casefold()) for each in headings]

    def only_parts_before(at: int) -> bool:
        return all(title in _PARTS for start, title in titled if start < at)

    openings = [start for start, title in titled if title == "introduction"]
    if keywords is not None and only_parts_before(keywords):
        openings = [start for start in openings if start > keywords] or openings
    if openings and only_parts_before(openings[0]):
        return openings[0]
    return None if openings or keywords is None or titled[0][0] < keywords else keywords


#: The keywords' label in the languages a second Abstract is printed in, at a line's start, as
#: it ends that Abstract: "Palabras clave", "DESCRITORES", "Schlüsselwörter".
_KEYWORDS_ELSEWHERE = re.compile(
    r"^[ \t]*(?:palabras[ -]claves?|palavras[ -]chaves?|descriptores|descritores|mots[ -]cl[ée]s"
    r"|schl[üu]sselw[öo]rter|schlagw[öo]rter|parole[ -]chiave|anahtar[ -](?:kelimeler|sözcükler)"
    r"|kata[ -]kunci|paraules[ -]clau|trefwoorden|nyckelord|słowa[ -]kluczowe|klíčová[ -]slova"
    r"|ключевые[ -]слова|关键词|關鍵詞|キーワード|key[ -]?words)(?!\w)[^\n]*",
    re.IGNORECASE | re.MULTILINE,
)
#: The most words a second Abstract holds: one with no end within them is not read apart.
_LONGEST = 600


def beside_lines(hidden: str, headings: list[Heading]) -> list[tuple[int, int]]:
    """Where each Abstract beside the paper's own runs in a PDF's text, whose title is a line
    of its own and no heading, as a PDF's text has only the headings it knows the names of:
    "RESUMEN", "Zusammenfassung", "Translational Abstract" (`_titles_an_abstract`), to the end
    of its keywords' line (`_KEYWORDS_ELSEWHERE`), or to the next heading or such a line, the
    first of them (Basile, 2026-11-29, "All three"; pdf-pubh-1, pdf-nurs-C1). None where none
    comes within `_LONGEST` words."""
    lines = [found for found in re.finditer(r"^[^\n]+$", hidden, re.MULTILINE)
             if _titles_an_abstract(found[0])]  # fmt: skip
    starts = [found.start() for found in lines]
    found = []
    for line in lines:
        ends = [*(each.start for each in headings if each.start > line.start()),
                *(start for start in starts if start > line.start())]  # fmt: skip
        keywords = _KEYWORDS_ELSEWHERE.search(hidden, line.end())
        if keywords is not None:
            ends.append(keywords.end())
        end = min(ends, default=None)
        if end is not None and len(hidden[line.end() : end].split()) <= _LONGEST:
            found.append((line.start(), end))
    return found


def _titles_an_abstract(line: str) -> bool:
    """Whether a PDF's line is the title of an Abstract beside the paper's own: the name in
    another language, its first letter a capital where the script has any, or each of its
    words on a capital, "Translational Abstract", as a line of running text is not."""
    words = line.split()
    if not 0 < len(words) <= 5 or words[0][0].islower() or not names_other_abstract(line):
        return False
    return "abstract" not in line.casefold() or not any(word[0].islower() for word in words)


#: What may stand on the line of an Abstract's title typed as a line beside its word: the
#: commands of type and place, and the braces around them.
_TITLE_COMMAND = (
    r"\\(?:bf|bfseries|textbf|it|itshape|textit|em|emph|sc|scshape|textsc|sf|sffamily|textsf"
    r"|large|Large|LARGE|huge|Huge|normalsize|small|centering|centerline|noindent|par)"
    r"(?![A-Za-z@])"
)
#: The line itself, "{\large{\bf Abstract}}" (tex-stat-me-1): its word, in any case, and
#: nothing that prints beside it but a stop or a colon.
_TITLE_LINE_OF = (
    rf"^(?P<before>(?:[ \t{{]|{_TITLE_COMMAND}|\\begin\{{center\}})*)(?:%s)"
    r"(?:[ \t.:}]|\\end\{center\}|\\\\)*$"
)
_TYPED_ABSTRACT = re.compile(_TITLE_LINE_OF % "abstract", re.IGNORECASE | re.MULTILINE)
#: The Introduction's title typed the same way, its number before it or not, which ends it.
_TYPED_INTRODUCTION = re.compile(_TITLE_LINE_OF % r"(?:[0-9IVX]+[.)]?[ \t~]+)?introduction",
                                 re.IGNORECASE | re.MULTILINE)  # fmt: skip
#: What says the line is a title: bold, or set in the middle of the page.
_SET_AS_A_TITLE = re.compile(r"\\(?:bf|bfseries|textbf|centering|centerline)(?![A-Za-z@])"
                             r"|\\begin\{center\}")  # fmt: skip


def typed(source: Source) -> list[tuple[int, int]]:
    """Where an Abstract runs whose title is a line of its own, bold or centred, and no heading
    (`_TYPED_ABSTRACT`): from the line to the next heading, to an Introduction's title typed
    as it is, or to a file input (Basile, 2026-11-29, "All three"; tex-stat-me-1). Only before
    the first heading, in a file with no Abstract the reader marks (`Reading.abstracts`), and
    where something ends it: a paper with no heading after the line is read as it was."""
    reading = source.reading
    if reading.abstracts or source.under or "abstract" in source.environments:
        return []
    headings = [heading.start for heading in reading.headings if heading.end != -1]
    found = next((line for line in _TYPED_ABSTRACT.finditer(source.text)
                  if _a_title_line(source, line, "abstract")), None)  # fmt: skip
    if found is None or (headings and headings[0] < found.start()):
        return []
    ends = [*headings, *(each.offset for each in reading.inputs),
            *(line.start() for line in _TYPED_INTRODUCTION.finditer(source.text)
              if _a_title_line(source, line, "introduction"))]  # fmt: skip
    end = min((at for at in ends if at > found.end()), default=None)
    return [] if end is None else [(found.start(), end)]


def _a_title_line(source: Source, line: re.Match, name: str) -> bool:
    """Whether a line that is only a section's `name` is a title as typed: the reader reads
    the name as prose, not in a comment or a definition, and the line is bold or set in the
    middle of the page, on itself or by the `center` around it alone."""
    if name not in source.reading.masked[line.start() : line.end()].lower():
        return False
    if any(start <= line.start() < end for start, end in source.reading.bodies):
        return False
    return bool(_SET_AS_A_TITLE.search(line[0])) or (
        source.text[: line.start()].rstrip().endswith("\\begin{center}")
        and source.text[line.end() :].lstrip().startswith("\\end{center}"))


def line_end(text: str, start: int) -> int:
    """Where the line of `text` that holds `start` ends, before its break."""
    end = text.find("\n", start)
    return len(text) if end < 0 else end
