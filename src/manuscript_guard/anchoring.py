"""Whether a review finding stands on words of the manuscript its reader read (item 1).

DESIGN.md, "What the panel finds of the defects we know": a reader sent only the title and
abstract raised every defect the example's first panel found, nearly always as major. A
finding raised is no evidence that the paper was read. So a finding quotes the words it is
about, or, for something missing, the heading of the section where it belongs, and the quote
is looked for in what the reading read, once, when the reading is filed: by `review --run`
in what each model was sent, and by `review --seal` in the files whose digests a reading
filed by hand carries, as they are written and as the build prints them.

**Found as G7 finds a passage in a work's source** (`gates.quotations.words_in`): folded as
G7 folds a quote, its white space, curly quotes, dashes and ligatures, as whole words, and
piece by piece in order where words are left out. Markdown's marks of emphasis, code and
tables are no words, and come out of both sides first; each side is then read as pandoc
prints it, a link as its text, a sub- or superscript as what it holds, its dashes as a
dash, and as it is written, and a quote stands where either reading is in the same reading
of a text. **A quote holds at
least `QUOTE_WORDS` words, or is the whole title of a heading there**: a word or two is
found in any paper, and the example's abstract has a bold "Methods." in its first
paragraph. Of a quote with words left out, only the pieces of two words or more count.

What is found is kept in the record, `quotes: {anchored: [...], unanchored: [...]}`, and
sealed with what the reader wrote. G11 reads that, and never the text: by the time `check`
runs the files may have changed, and the results whose values the build prints with them.

**The title is part of what every reading read** (`titles_read`). A model is sent
paper.yaml's title and short title with the manuscript, and a person reads a paper under
its title. A manuscript whose files carry no title has it only in paper.yaml, and a quote of
it was counted unanchored, as though the paper had not been read (Drug_Japan D41). So both
are looked in beside the files, each as a text of its own, named for where it stands.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from manuscript_guard.gates.quotations import _ELIDED, _SIC, words_in
from manuscript_guard.literature.sources import WORDS_BESIDE, _words_of, normalise

#: The fewest words a quote holds, unless it is a heading's title: the fewest G7 wants beside
#: a value for the quote to show what the value is of.
QUOTE_WORDS = WORDS_BESIDE
#: The fields of paper.yaml every reading read with the manuscript, each by the name a quote
#: found in it is placed under, in place of a file's (Drug_Japan D41).
PAPER_TITLES = {"title": "paper.yaml: title", "short_title": "paper.yaml: short title"}

#: Markdown's marks of emphasis and code, which are no part of a word: taken out.
_MARKS = re.compile(r"[*_`]")
#: A pipe between a table's cells, which stands between words: a space.
_CELLS = re.compile(r"\|")
#: The hashes that open a heading's line.
_HASHES = re.compile(r"(?m)^[ \t]{0,3}#+[ \t]*")
#: A Markdown link, which pandoc prints as its text, wrapped over lines or not.
_LINK = re.compile(r"\[([^\]]*)\]\([^)\s]*\)")
#: Pandoc's subscript and superscript, `H~2~O` and `10^3^`, printed as what they hold.
_SCRIPTS = re.compile(r"([~^])([^\s~^]+)\1")
#: Pandoc's dashes, `--` and `---`, which Word prints as an en and an em dash, and which
#: `normalise` folds to one hyphen.
_DASHES = re.compile(r"-{2,}")
#: A section's number before its title, "2.", "2.1", "12", "S1." or "S1.2", which a reader
#: may leave out: one or two digits, or dotted, so that a year opening a title stays in it
#: (round 1 of #581: "2020 cohort" was titled "cohort"), and after a letter only with its
#: point, so that "B12 deficiency" keeps its first word (round 2).
_NUMBER = re.compile(
    r"^(?:\d{1,2}(?:\.\d+)*\.?|[a-z]\d{1,2}(?:(?:\.\d+)+\.?|\.)|\d+(?:\.\d+)+\.?)\s+"
)
#: The point after a lettered section's number, "S1.", which a reader may leave out.
_POINT = re.compile(r"^([a-z]\d{1,2}(?:\.\d+)*)\.(?=\s)")
#: The fewest words a piece of a quote with words left out holds for it to count.
_PIECE_WORDS = 2
#: What may close a heading or a quote of one, "Methods." or "Methods:".
_CLOSING = " .:;,"


def plain(text: str) -> str:
    """`text` without the marks Markdown sets around words: emphasis, code, a table's cell
    walls and a heading's hashes; a link as its text, a sub- or superscript as what it
    holds, and a pandoc dash as one hyphen, as Word prints them (round 1 of #581)."""
    return _written(_DASHES.sub("-", _SCRIPTS.sub(r"\2", _LINK.sub(r"\1", text))))


def _written(text: str) -> str:
    """`text` as it is written, less Markdown's marks around words: what a model sent the
    Markdown may copy part of a link or a script from (round 2 of #581)."""
    return _CELLS.sub(" ", _MARKS.sub("", _HASHES.sub("", text)))


def _titles(text: str) -> set[str]:
    """A heading's title, or a quote of one, as the two are compared: folded, without a
    closing stop, and without the section's number or with it, a lettered one's point
    aside ("S1 Code lists" is "S1. Code lists", the fix-only round of #581)."""
    folded = normalise(plain(text)).lower().strip(_CLOSING)
    return {title for title in (_NUMBER.sub("", folded).strip(_CLOSING),
                                _POINT.sub(r"\1", folded)) if title}  # fmt: skip


def words(quote: str) -> int:
    """How many words a quote holds, less what marks words left out: a word is a run between
    spaces with a letter or a digit in it, a run of a script written without spaces counted
    as G7 counts the words beside a value (`literature.sources._words_of`). Where words are
    left out, only the pieces of two words or more count: a word between elisions is found
    in almost any paper (round 1 of #581; Basile, 2026-11-07)."""
    pieces = _ELIDED.split(_SIC.sub(" ", plain(quote)))
    counted = [
        sum(len(_words_of(run)) or any(char.isdigit() for char in run) for run in piece.split())
        for piece in pieces
    ]
    return sum(count for count in counted if count >= _PIECE_WORDS)


@dataclass(frozen=True)
class Read:
    """What a reading read, as its quotes are looked for in it: each text folded as it is
    printed, the titles of its headings, and each text folded as it is written."""

    texts: tuple[str, ...]
    titles: frozenset[str]
    written: tuple[str, ...] = ()


def read_of(texts: Iterable[str], *, latex: bool = False) -> Read:
    """`texts`, the manuscript's files as a reader read them, with their headings: Markdown's
    as pandoc reads them, or LaTeX's sectioning commands."""
    texts = tuple(texts)
    found: set[str] = set()
    for text in texts:
        found |= set(_headings(text, latex))
    return Read(
        texts=tuple(normalise(plain(text)).lower() for text in texts),
        titles=frozenset(title for heading in found for title in _titles(heading)),
        written=tuple(normalise(_written(text)).lower() for text in texts),
    )


def titles_read(paper: object) -> dict[str, str]:
    """paper.yaml's title and short title, where it gives them, each by the name a quote
    found in it is placed under (`PAPER_TITLES`): looked in beside the manuscript's files by
    `review --run` and `review --seal` alike, always, since every reader read them
    (Drug_Japan D41)."""
    if not isinstance(paper, Mapping):
        return {}
    found = {name: paper.get(key) for key, name in PAPER_TITLES.items()}
    return {name: value for name, value in found.items()
            if isinstance(value, str) and value.strip()}  # fmt: skip


def _headings(text: str, latex: bool) -> list[str]:
    if latex:
        from manuscript_guard.text.latex.mask import read

        try:
            return [heading.title for heading in read(text).headings]
        except (ValueError, RecursionError):
            return []
    from manuscript_guard.text.blocks import find_headings

    return [heading.title for heading in find_headings(text)]


def stands(quote: str, read: Read) -> bool:
    """Whether `quote` is a heading's whole title in what was read, or holds `QUOTE_WORDS`
    words or more that stand there as words of their own, in one of its texts: read as
    printed in the text as printed, or as written in the text as written, so that half a
    link copied as it was sent stands too (round 2 of #581)."""
    if _titles(quote) & read.titles:
        return True
    if words(quote) < QUOTE_WORDS:
        return False
    printed, written = plain(quote), _written(quote)
    return any(words_in(text, printed) for text in read.texts) or any(
        words_in(text, written) for text in read.written
    )


def quoted(finding: Mapping[str, object]) -> bool:
    """Whether a finding gives a quote: some text that is not all white space."""
    quote = finding.get("quote")
    return isinstance(quote, str) and bool(quote.strip())


def sort_quotes(
    findings: Iterable[Mapping[str, object]], read: Read, *, must_quote: bool
) -> dict[str, list[str]]:
    """The ids of the findings whose quote stands in what was read, and of the rest. A
    finding that quotes nothing is unanchored where its reader had to quote (a model's,
    D1.2), and in neither list where it did not (a person's)."""
    anchored: list[str] = []
    unanchored: list[str] = []
    for finding in findings:
        if not quoted(finding):
            if must_quote:
                unanchored.append(str(finding["id"]))
            continue
        quote = str(finding["quote"])
        (anchored if stands(quote, read) else unanchored).append(str(finding["id"]))
    return {"anchored": anchored, "unanchored": unanchored}


__all__ = [
    "PAPER_TITLES",
    "QUOTE_WORDS",
    "Read",
    "plain",
    "quoted",
    "read_of",
    "sort_quotes",
    "stands",
    "titles_read",
    "words",
]
