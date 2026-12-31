"""Whether a text may still print some words, however it types them.

`*P* value`, `$\\alpha$-blocker` and `2010--2012` are not in a text as somebody who read it printed
quotes them. No sign is read here as pandoc prints it: a rule for each was tried first, and missed a
quotation's `>`, a curly quote, a caption and a note one after the other. **Letters and figures
alone are compared, in their order**, in the text as it is typed, and in the text without what
stands between words that print side by side: citations, notes, addresses, attributes, tags and TeX.

**In doubt they print.** Words said to print that do not leave a finding open that somebody then
reads. Words said to be gone that print hide it.
"""

from __future__ import annotations

import html
import re
import unicodedata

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
#: Words in brackets with none within, the sign of a note before them, and the address, the
#: attributes or the name of an address after them.
_BRACKETS = re.compile(
    r"(\^?)\[([^\[\]]*)\]"
    rf"(?:\((?:{_BLANK_LINE}[^()]|\([^()]*\))*\)|\{{[^{{}}]*\}}|\[[^\[\]]*\])?"
)
_CITED = r"(?<!\w)@(?:\w[\w:.#$%&+?~/-]*|\{[^{}]*\})"
_CITATION = re.compile(_CITED)
_NO_WORD = re.compile(
    r"</?[A-Za-z][^<>]*>|`[^`]*`\{=[^{}]*\}|\{\s*(?:[#.]|[\w:-]+\s*=)[^{}]*\}|" + _CITED
)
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
    typed = html.unescape(text)
    return Reading(typed), Reading(_words_of(typed))


def _words_of(text: str) -> str:
    for _deep in range(_DEEPEST):
        text = _BRACKETS.sub(_kept, text)
    return _NO_WORD.sub("", _COMMAND.sub(_command, text))


def _kept(found: re.Match[str]) -> str:
    """What prints in the sentence of words in brackets: a link's, and no note's or citation's."""
    noted = found[1] or found[2].startswith("^")
    return "" if noted or _CITATION.search(found[2]) else found[2]


def _command(found: re.Match[str]) -> str:
    name = found[1].removeprefix("var")
    return name if name in _NAMED else ""


__all__ = ["Reading", "readings"]
