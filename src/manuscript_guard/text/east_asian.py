"""Chinese, Japanese and Korean text, for what reads numbers.

These languages put no space between words, and Chinese and Japanese type their marks full
width. "在120名参与者中，46名好转，比值比为1.82（95%" was read as one number, since a number ran
to the next space: the audit said of four right numbers that they were in no output, and said the
same, word for word, of the sentence with one of them wrong.

A number ends where one of these characters stands (`BESIDE`), but for a full-width mark that is
part of it, the sign of "－0.51", the point of "１．８２", "38.3％" (`KEPT`). A rule written for
English then reads the text with an edge there and each full-width form as the plain one
(`apart`): "\\b" sees no edge between a Han character and a digit, so "参加者の95% CI" was no
interval's level. A rule written for these languages needs their words, and reads the text with
its full-width forms as the plain ones and no more (`folded`).

Each view is as long as the text, character for character, and a text with none of these
characters is its own view: nothing here changes how an English paper is read.
"""

from __future__ import annotations

import re


def _span(low: int, high: int) -> str:
    """A range of a character class, from code point to code point."""
    return f"{chr(low)}-{chr(high)}"


#: The scripts, by the blocks of Unicode that hold them.
SCRIPTS = {
    "Han": _span(0x3400, 0x4DBF) + _span(0x4E00, 0x9FFF) + _span(0xF900, 0xFAFF)
    + _span(0x20000, 0x2EBEF),
    "Hiragana": _span(0x3040, 0x309F),
    "Katakana": _span(0x30A0, 0x30FF) + _span(0x31F0, 0x31FF) + _span(0xFF66, 0xFF9F),
    "Hangul": _span(0x1100, 0x11FF) + _span(0x3130, 0x318F) + _span(0xAC00, 0xD7AF),
}  # fmt: skip
#: Their marks and signs: "。", "、", "「", the wave dash of a range and the "々" that repeats a
#: character; the unit in one square, "㎎"; and every full-width form that is no digit and no
#: letter, the half-width "｡" among them.
_MARKS = (
    _span(0x3001, 0x303F) + _span(0x3300, 0x33FF) + _span(0xFF01, 0xFF0F) + _span(0xFF1A, 0xFF20)
    + _span(0xFF3B, 0xFF40) + _span(0xFF5B, 0xFF65) + _span(0xFFE0, 0xFFE6)
)  # fmt: skip
#: The full-width forms of ASCII's printable characters, each as the plain one.
_PLAIN = {0xFF01 + offset: 0x21 + offset for offset in range(0x5E)}
_FULL_WIDTH = _span(0xFF01, 0xFF5E)

#: What a number is cut from, the inside of a character class.
BESIDE = "".join(SCRIPTS.values()) + _MARKS
#: And what stands in it all the same, as part of a number: a point between two digits, a sign
#: before one, a percent sign after one, and the comma of thousands where the digits are full
#: width too. After plain digits that comma is a clause's or a list's, "分别为12，15，18例".
KEPT = (
    f"(?<=\\d){chr(0xFF0E)}(?=\\d)|[{chr(0xFF0B)}{chr(0xFF0D)}](?=\\d)|(?<=\\d){chr(0xFF05)}"
    f"|(?<=[{_span(0xFF10, 0xFF19)}]){chr(0xFF0C)}(?=[{_span(0xFF10, 0xFF19)}]{{3}}(?!\\d))"
)

_ANY = re.compile(f"[{BESIDE}{_FULL_WIDTH}]")
_CUT = re.compile(f"[{BESIDE}]")
#: An edge to every rule: no letter, no digit, no space, and in no rule's pattern. A space would
#: be a gap, and "grade为3" the label "grade 3".
EDGE = "\x02"


def holds(text: str) -> bool:
    """Whether `text` holds any of these characters."""
    return not text.isascii() and _ANY.search(text) is not None


def folded(text: str) -> str:
    """`text` with each full-width form as the plain one."""
    return text.translate(_PLAIN) if holds(text) else text


def apart(text: str, edge: str = EDGE) -> str:
    """`folded`, with an edge in the place of each character a word of these languages is
    written in, and of each of their marks that has no plain form."""
    return _CUT.sub(edge, text.translate(_PLAIN)) if holds(text) else text


__all__ = ["BESIDE", "EDGE", "KEPT", "SCRIPTS", "apart", "folded", "holds"]
