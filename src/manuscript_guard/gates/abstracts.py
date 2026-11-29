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
from bisect import bisect_right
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
    r"[ \t]*(?:palabras[ -]claves?|palavras[ -]chaves?|descriptores|descritores|mots[ -]cl[ée]s"
    r"|schl[üu]sselw[öo]rter|schlagw[öo]rter|parole[ -]chiave|anahtar[ -](?:kelimeler|sözcükler)"
    r"|kata[ -]kunci|paraules[ -]clau|trefwoorden|nyckelord|słowa[ -]kluczowe|klíčová[ -]slova"
    r"|ключевые[ -]слова|关键词|關鍵詞|キーワード)(?!\w)",
    re.IGNORECASE,
)
#: The most words an Abstract found here holds: one with no end within them is not read apart.
_LONGEST = 600


def beside_lines(hidden: str, headings: list[Heading]) -> list[tuple[int, int]]:
    """Where each Abstract beside the paper's own runs in a PDF's text, whose title is a line
    of its own and no heading, as a PDF's text has only the headings it knows the names of:
    "RESUMEN", "Zusammenfassung", "Translational Abstract" (`_titles_an_abstract`), to the end
    of its keywords' line (`_KEYWORDS_ELSEWHERE`) (Basile, 2026-11-29, "All three"; pdf-pubh-1,
    pdf-nurs-C1). None where a heading or another such line comes first, or where no keywords
    come within `_LONGEST` words: a "Visual Abstract" that labels a figure has none, and the
    text after it is the main text's (round 1 of #875). One pass over the text."""
    stops = sorted(each.start for each in headings)
    found: list[tuple[int, int]] = []
    opened: re.Match | None = None
    for line in re.finditer(r"^[^\n]+$", hidden, re.MULTILINE):
        if opened is not None and _labels_keywords(line[0]):
            at = bisect_right(stops, opened.start())
            apart = at < len(stops) and stops[at] < line.start()
            if not apart and len(hidden[opened.end() : line.start()].split()) <= _LONGEST:
                found.append((opened.start(), line.end()))
            opened = None
        elif _titles_an_abstract(line[0]):
            opened = line
    return found


def _labels_keywords(line: str) -> bool:
    """Whether a line opens on the keywords' label, in English (`_KEYWORDS_LABEL`) or in another
    language, a capital first where the script has any: not a running line that wraps at
    "keywords such as dunes" (round 2 of #875)."""
    if _KEYWORDS_LABEL.match(line):
        return True
    return _KEYWORDS_ELSEWHERE.match(line) is not None and not line.lstrip()[0].islower()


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
#: A line that is only a section's title, its word or words, and nothing that prints beside
#: it but a stop or a colon: "{\large{\bf Abstract}}" (tex-stat-me-1).
_TITLE_LINE_OF = (
    rf"^(?P<before>(?:[ \t{{]|{_TITLE_COMMAND}|\\begin\{{center\}})*)(?P<title>%s)"
    r"(?:[ \t.:}]|\\end\{center\}|\\\\)*$"
)
_TYPED_ABSTRACT = re.compile(_TITLE_LINE_OF % "abstract", re.IGNORECASE | re.MULTILINE)
#: The Introduction's title typed the same way, its number before it or not, which ends it.
_TYPED_INTRODUCTION = re.compile(_TITLE_LINE_OF % r"(?:[0-9IVX]+[.)]?[ \t~]+)?introduction",
                                 re.IGNORECASE | re.MULTILINE)  # fmt: skip
#: What sets words as a title's are, wherever it stands: bold, small capitals, underlined or
#: in the middle of the page, "\vskip 12pt\noindent{\bf Background}", the first words of a
#: sentence among them; not the keywords' label.
_SET_APART = re.compile(
    r"\\(?:textbf|bfseries|bf|textsc|scshape|sc|underline|centerline|centering"
    r"|begin\{center\})(?![A-Za-z@])(?![ \t{]*(?:key[ -]?words|index terms)\b)",
    re.IGNORECASE,
)
#: What says the line is a title: bold, or set in the middle of the page.
_SET_AS_A_TITLE = re.compile(r"\\(?:bf|bfseries|textbf|centering|centerline)(?![A-Za-z@])"
                             r"|\\begin\{center\}")  # fmt: skip
_CENTER = "\\begin{center}"
#: How far from a line the `center` around it alone is looked for, in characters.
_BESIDE = 80


def typed(source: Source) -> list[tuple[int, int]]:
    """Where an Abstract runs whose title is a line of its own, bold or centred, and no heading
    (`_TYPED_ABSTRACT`): from the line to the Introduction's title, a heading or typed as it is
    (Basile, 2026-11-29, "All three"; tex-stat-me-1). Only before the first heading, in a file
    with no Abstract the reader marks (`Reading.abstracts`), where the Introduction's is the
    next title, within `_LONGEST` words, with no file input and nothing set as a title is
    between (`_SET_APART`). Whatever else comes next, another section's heading, a title typed
    some other way or none, nothing says where the Abstract ends, and the paper is read as it
    was (Basile, 2026-11-30, "Strict rule"; rounds 1 to 3 of #875)."""
    reading = source.reading
    if reading.abstracts or source.under or "abstract" in source.environments:
        return []
    headings = [heading for heading in reading.headings if heading.end != -1]
    found = next((line for line in _TYPED_ABSTRACT.finditer(source.text)
                  if _a_title_line(source, line)), None)  # fmt: skip
    if found is None or (headings and headings[0].start < found.start()):
        return []
    at = found.end()
    ends = [heading.start for heading in headings[:1] if _titles_the_introduction(heading.title)]
    ends += [_where_it_opens(source.text, line)
             for line in _TYPED_INTRODUCTION.finditer(source.text, at)
             if _a_title_line(source, line)]  # fmt: skip
    end = min(ends, default=None)
    between = [*(heading.start for heading in headings), *(each.offset for each in reading.inputs)]
    if (end is None or any(at <= each < end for each in between)
            or _SET_APART.search(source.text, at, end) is not None
            or len(reading.masked[at:end].split()) > _LONGEST):  # fmt: skip
        return []
    return [(found.start(), end)]


def _titles_the_introduction(title: str) -> bool:
    return plain_title(title).rstrip(" .:").casefold() == "introduction"


def _where_it_opens(text: str, line: re.Match) -> int:
    """Where a title typed as a line opens: at the `center` opened on the line before it, where
    one is."""
    near = max(0, line.start() - _BESIDE)
    before = text[near : line.start()].rstrip()
    return near + len(before) - len(_CENTER) if before.endswith(_CENTER) else line.start()


def _a_title_line(source: Source, line: re.Match) -> bool:
    """Whether a line that is only a section's title is one as typed: the reader reads its
    words as prose, not in a comment or a definition, and the line is bold or set in the
    middle of the page, on itself or by the `center` around it alone."""
    word = line.start("title")
    if source.reading.masked[word] != source.text[word]:
        return False
    if any(start <= line.start() < end for start, end in source.reading.bodies):
        return False
    return bool(_SET_AS_A_TITLE.search(line[0])) or (
        source.text[max(0, line.start() - _BESIDE) : line.start()].rstrip().endswith(_CENTER)
        and source.text[line.end() : line.end() + _BESIDE].lstrip().startswith("\\end{center}"))


def line_end(text: str, start: int) -> int:
    """Where the line of `text` that holds `start` ends, before its break."""
    end = text.find("\n", start)
    return len(text) if end < 0 else end
