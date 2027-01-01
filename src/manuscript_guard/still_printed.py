"""Whether a text may still print some words, however it types them.

`*P* value`, `$\\alpha$-blocker` and `2010--2012` are not in a text as somebody who read it printed
quotes them. No sign is read here as pandoc prints it: a rule for each was tried first, and missed a
quotation's `>`, a curly quote, a caption and a note one after the other. **Letters and figures
alone are compared, in their order**, in the text as it is typed, and in the text without what
stands between words that print side by side: citations, notes, addresses, attributes, tags and TeX.
A note's own words are read there too, below the text, as they print.

**In doubt they print.** Words said to print that do not leave a finding open that somebody then
reads. Words said to be gone that print hide it.
"""

from __future__ import annotations

import re
import unicodedata

from manuscript_guard.character_references import unescaped
from manuscript_guard.suggestions import found_in

#: Each Greek letter by its name, as TeX has it: `\alpha`, and "\alpha-blocker" typed as a letter.
_GREEK_LETTER = re.compile(r"GREEK (SMALL|CAPITAL) LETTER (?:FINAL )?([A-Z]+)")
_GREEK = {
    code: name[2].lower() if name[1] == "SMALL" else name[2].capitalize()
    for code in range(0x391, 0x3CA)
    if (name := _GREEK_LETTER.fullmatch(unicodedata.name(chr(code), "").replace("LAMDA", "LAMBDA")))
}
#: The commands of TeX that print their own name.
_NAMED = frozenset({*_GREEK.values(), "exp", "ln", "log", "max", "min", "sin", "cos", "tan"})
_COMMAND = re.compile(r"\\([A-Za-z]+)\*?")

# In each pattern a class leaves its own opening sign out, so that a long row of them that nothing
# closes is read once.
_BLANK_LINE = r"(?!\n[ \t]*\n)"
#: Words in brackets with none within, the sign of a note or of a picture before them, and the
#: address, the attributes or the name of an address after them.
_BRACKETS = re.compile(
    r"([\^!]?)\[([^\[\]]*)\]"
    rf"((?:\((?:{_BLANK_LINE}[^()]|\([^()]*\))*\)|\{{[^{{}}]*\}}|\[[^\[\]]*\])?)"
)
_CITED = r"(?<!\w)@(?:\w[\w:.#$%&+?~/-]*|\{[^{}]*\})"
_CITATION = re.compile(_CITED)
#: What follows the words of a link, a caption or a span. A citation or a note's mark does not.
_LINKED = re.compile(r"[({]|\[(?!\^)[^@\]]*\]")
_NO_WORD = re.compile(r"`[^`]*`\{=[^{}]*\}|\{\s*(?:[#.]|[\w:-]+\s*=)[^{}]*\}|" + _CITED)
#: The tags that end a line or a cell, so that the words on their two sides are two.
_APART = re.compile(r"</?(?:br|p|div|td|th|tr|li)\b", re.IGNORECASE)
#: A citation in a note, in a caption.
_DEEPEST = 3


class Reading:
    """One way to read a text: its letters and figures in their order, and which of them begin or
    end a word."""

    def __init__(self, text: str) -> None:
        self.text = text
        # One letter for "e" and its accent, and for a raised figure and the figure.
        spelled = unicodedata.normalize("NFKC", text).translate(_GREEK)
        at = [place for place, char in enumerate(spelled) if char.isalnum()]
        self.row = "".join(spelled[place] for place in at)
        self._begins = [place == 0 or not spelled[place - 1].isalnum() for place in at]
        self._ends = [not spelled[place + 1 : place + 2].isalnum() for place in at]

    def times(self, row: str) -> int:
        """How often the letters `row` are in it as whole words."""
        found, at = 0, self.row.find(row)
        while row and at >= 0:
            found += self._begins[at] and self._ends[at + len(row) - 1]
            at = self.row.find(row, at + 1)
        return found

    def prints(self, words: str, instead: str) -> bool:
        """Whether it may print `words`, but for those within the words given `instead`: "patients,
        who" within "patients who". Words without a letter cannot be told, so they may."""
        row = Reading(words).row
        within = Reading(instead).times(row)
        return not row or self.times(row) > within * (
            len(found_in(self.text, instead)) if within else 0)  # fmt: skip


def readings(text: str) -> tuple[Reading, Reading]:
    """The ways `text`, Markdown without its comments, is read: as it is typed, and without what
    is no word of it."""
    typed = unescaped(text)
    return Reading(typed), Reading(_words_of(typed))


def _words_of(text: str) -> str:
    from manuscript_guard.roundtrip import _INLINE

    notes: list[str] = []
    for _deep in range(_DEEPEST):
        text = _BRACKETS.sub(lambda found: _kept(found, notes), text)
    text = "\n\n".join([text, *notes])
    # A tag has the form of one: "<LOD" and a later ">" are signs, with words between them.
    text = re.sub(_INLINE["html"][1], lambda tag: " " if _APART.match(tag[0]) else "", text)
    return _NO_WORD.sub("", _COMMAND.sub(_command, text))


def _kept(found: re.Match[str], notes: list[str]) -> str:
    """What prints in the sentence of words in brackets: a link's or a caption's, though it names a
    work, and no citation's. A note's go to `notes`, which print below the text."""
    sign, words, after = found.groups()
    if sign == "^":
        notes.append(words)
    cited = _CITATION.search(words) and sign != "!" and not _LINKED.match(after)
    return "" if sign == "^" or words.startswith("^") or cited else words


def _command(found: re.Match[str]) -> str:
    name = found[1].removeprefix("var")
    return name if name in _NAMED else ""


__all__ = ["Reading", "readings"]
