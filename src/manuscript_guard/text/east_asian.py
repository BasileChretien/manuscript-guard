"""Chinese, Japanese and Korean text, for what reads numbers.

These languages put no space between words, and Chinese and Japanese type their marks full
width. "在120名参与者中，46名好转，比值比为1.82（95%" was read as one number, since a number ran
to the next space: the audit said of four right numbers that they were in no output, and said the
same, word for word, of the sentence with one of them wrong.

A number ends where one of these characters stands (`BESIDE`), but for what is part of it
(`KEPT`): a full-width mark, the sign of "－0.51", the point of "１．８２", "38.3％"; and the
character that multiplies it, "46万", which is 460,000 and no 46. What reads numbers out of a text,
the outputs' and the Abstract's, reads it with a space in the place of each other character
(`numerals`), so that it finds the numbers `tokens.find_atoms` does.

A rule written for English reads the text with an edge there and each full-width form as the
plain one (`apart`): "\\b" sees no edge between a Han character and a digit, so "参加者の95% CI" was
no interval's level. A rule written for these languages needs their words, and reads the text with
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
#: The characters that multiply the number before them, one or several, "3百万", in Chinese,
#: Japanese and Korean: a number cut from one is another number. Not where the character opens
#: another word: a unit, "5千克", 5 kg; a word of allocation, "1:1割付"; "2成分", two components;
#: "SGLT2억제제", an inhibitor. The words that "成" opens have no end, so what may follow a tenth
#: is listed instead. Nor after a name's digit, "IL-6만", which nothing multiplies.
#: "만" is "only" in Korean too: "46만" stays whole, and is named rather than taken for 46.
#: 道 and 字 count things as well, "3千道题", so a unit they open is listed whole.
_UNITS = "道[尔爾]|[电電]子伏|字[节節]|[碱鹼]基|[贝貝]可"
_MULTIPLIER = (
    f"(?:[万萬億亿만]|千(?![克米卡焦瓦伏帕赫]|{_UNITS})|百(?!分)|十(?!二)"
    f"|兆(?![赫帕瓦焦伏欧歐]|{_UNITS})|割(?![合り付当振])|成(?=[的以左多强強の患病受\\d]|\\W|$)"
    "|억(?!제)|할(?!당)|[십백천조])"
)
#: A look back has one width, so there is one for each: "L929", "IL-6", "PM2.5", "CA19-9".
_NO_NAME = "".join(
    [f"(?<![A-Za-z]{gap}\\d{{{n}}})" for gap in ("", "[-.]") for n in range(1, 5)]
    + [f"(?<![A-Za-z]\\d{{{m}}}[-.]\\d{{{n}}})" for m in range(1, 4) for n in range(1, 4)]
)
MULTIPLIED = rf"(?<=\d){_NO_NAME}{_MULTIPLIER}+"
#: And what stands in it all the same, as part of a number: what multiplies it, a point between
#: two digits, a sign before one, a percent sign after one, and the comma of thousands where the
#: digits are full width too. After plain digits that comma is a clause's or a list's,
#: "分别为12，15，18例".
KEPT = (
    f"{MULTIPLIED}"
    f"|(?<=\\d){chr(0xFF0E)}(?=\\d)|[{chr(0xFF0B)}{chr(0xFF0D)}](?=\\d)|(?<=\\d){chr(0xFF05)}"
    f"|(?<=[{_span(0xFF10, 0xFF19)}]){chr(0xFF0C)}(?=[{_span(0xFF10, 0xFF19)}]{{3}}(?!\\d))"
)

_ANY = re.compile(f"[{BESIDE}{_FULL_WIDTH}]")
_CUT = re.compile(f"(?P<kept>{MULTIPLIED})|[{BESIDE}]")
_NOT_A_NUMBER_S = re.compile(f"(?P<kept>{KEPT})|[{BESIDE}]")
#: An edge to every rule: no letter, no digit, no space, and in no rule's pattern. A space would
#: be a gap, and "grade为3" the label "grade 3".
EDGE = "\x02"


def holds(text: str) -> bool:
    """Whether `text` holds any of these characters."""
    return not text.isascii() and _ANY.search(text) is not None


def folded(text: str) -> str:
    """`text` with each full-width form as the plain one."""
    return text.translate(_PLAIN) if holds(text) else text


def apart(text: str) -> str:
    """`folded`, with an edge in the place of each character a word of these languages is
    written in, and of each of their marks that has no plain form. What multiplies a number
    stays, a letter to every rule: "2000万" is no year."""
    if not holds(text):
        return text
    return _CUT.sub(lambda found: found["kept"] or EDGE, text.translate(_PLAIN))


def numerals(text: str) -> str:
    """`text` for what looks numbers up in it by a pattern: each number as `tokens.find_atoms`
    cuts it, folded, and a space in the place of every other character of these languages and
    of each of their marks, "，" among them: made a comma, "12，15，18例" was 121518."""
    if not holds(text):
        return text
    return _NOT_A_NUMBER_S.sub(lambda found: found["kept"] or " ", text).translate(_PLAIN)


__all__ = [
    "BESIDE", "EDGE", "KEPT", "MULTIPLIED", "SCRIPTS", "apart", "folded", "holds", "numerals",
]  # fmt: skip
