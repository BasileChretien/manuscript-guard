"""Whether a quotation states a number or a date itself, for an entry the tool writes.

G7 looks for a value's display in its quotation and takes a number with a decimal after it or a
minus before it, as it must for a ledger written by hand: "14" is in "14.3", in "-14" and in "<14",
none of which states 14. An entry `record` writes is held to more (`literature/recording.py`).

**What may stand beside a number is listed, and everything else is refused.** The first rule listed
what may not, and each review found forms nobody had thought of: a power of ten set apart, a
currency sign between a minus and its number, MEDLINE's "< or = 0.05" (rounds 3 and 4 of #1206). A
form missing here costs a refusal, and the person can write that entry by hand; one missing there
recorded a wrong number.
"""

from __future__ import annotations

import re
import unicodedata

from manuscript_guard.dates import Dated, dates_in, readings
from manuscript_guard.literature.sources import UNSPACED, _printed_forms, normalise

#: A letter of a script written without spaces, where a number follows its word directly.
_JOINED = "".join(f"{chr(low)}-{chr(high)}" for _, blocks in UNSPACED for low, high in blocks)
_CURRENCY = "$\N{EURO SIGN}\N{POUND SIGN}\N{YEN SIGN}"
_LIMIT = ("<>\N{LESS-THAN OR EQUAL TO}\N{GREATER-THAN OR EQUAL TO}\N{LESS-THAN OVER EQUAL TO}"
          "\N{GREATER-THAN OVER EQUAL TO}\N{LESS-THAN OR SLANTED EQUAL TO}"
          "\N{GREATER-THAN OR SLANTED EQUAL TO}")  # fmt: skip
_TIMES = "*\N{MULTIPLICATION SIGN}\N{MIDDLE DOT}\N{BULLET OPERATOR}\N{DOT OPERATOR}"
#: The marks of a table's note, beside its stars.
_NOTE = "\N{DAGGER}\N{DOUBLE DAGGER}\N{SECTION SIGN}\N{PILCROW SIGN}"

#: What a number may follow, with its minus or without one. A text is normalised: every dash is "-".
_BEFORE = re.compile(rf"""(?:
    ^ | [(\[{{|\u3001\u3002\u300c\u300e]             # the start, a bracket, a Japanese mark
  | (?<![0-9])["'] | \.\.                            # a quotation mark, an ellipsis
  | [^\W\d_][ ] | [.,;:!?%)\]"'|][ ]                 # a word, or what ends one, and a space
  | [\w%)\]][ ]?=[ ]?                                # "P = ", "n="
  | \N{{PLUS-MINUS SIGN}}[ ]? | \+/-[ ]?
  | [\w%)\]][:;]                                     # the ratio "3:1"
  | [{_JOINED}](?<![0-9]\u30fb)(?<![^\u30a1-\u30fa]\u30fc)[.,]?  # no decimal's "3・14", no dash
  | [0-9{_JOINED}]~
)$""", re.VERBOSE)  # fmt: skip
#: What only a number with no minus may follow: another number, the dash of a range, a stroke.
_BEFORE_UNSIGNED = re.compile(r"(?:[0-9] |[0-9%)\]]-|[0-9%)\]] - |[\w%)]/|[0-9] / )$")
#: And what one with a minus may: the dash of a range, "-2.1--0.7".
_BEFORE_SIGNED = re.compile(r"[0-9%)\]](?:-| - )$")
#: The hyphen of "day-14". Before a decimal it may be a minus: "SMD-0.5".
_HYPHEN = re.compile(r"[A-Za-z\u00c0-\u024f]-$")
#: A currency or a plus sign belongs to the number, so what stands before it counts: "-$1,200".
_SIGN = re.compile(rf"(?:[A-Z]{{0,3}}[{_CURRENCY}] ?|\+)$")
#: What turns a word or a "=" that may stand there: "minus 0.5", "< or = 0.05", "x 10 -9".
_TURNED = re.compile(rf"(?i:\bminus $|[{_LIMIT}] ?(?:or ?)?= ?$)|[0-9][eE]-$"
                     rf"|(?:[{_TIMES}]|(?<![A-Za-z])[xX]) ?10 ?-?$")  # fmt: skip
#: In a table's row, whose cells stand a space apart: another cell, its stars, or an empty one's
#: dash.
_BEFORE_CELL = re.compile(rf"[0-9*{_NOTE}-] $")

#: What may follow a number.
_AFTER = re.compile(rf"""
    $ | [;:!?)\]}}%\u2030\u00b0|\u3001\u3002\u300d\u300f{_CURRENCY}{_NOTE}\N{{PLUS-MINUS SIGN}}]
  | [.,"'](?![0-9])
  | \*+(?![*0-9]|[ ]10)                              # the stars of significance
  | /(?=[\w ]) | ~(?=[0-9]) | -(?=[\w -])            # "12/45", "10~14", "18-65", "3-fold"
  | [ ]?\+/-
  | [ ]?(?![eE][-+]?[0-9]|[xX][ ]?[0-9])[^\W\d_]     # a word or a unit; not "e-9", not "x 10"
  | [ ](?:[0-9(\[%\u2030\u00b0|"'/&={_CURRENCY}{_LIMIT}{_NOTE}\N{{PLUS-MINUS SIGN}}-]
        | [.,;:)\]](?![0-9]) | \*+(?![*0-9]|[ ][0-9]))
""", re.VERBOSE)  # fmt: skip
#: What may follow one that has its decimals: the comma of "(2.1,3.2)", and the stop and the
#: reference number of "was 14.3.12 It did not", as the text of a PDF gives them.
_AFTER_DECIMALS = re.compile(r",[0-9]|\.[0-9]{1,3}(?:[,-][0-9]{1,3})*(?: |$)")


def states_date(quote: str, display: str, dated: Dated) -> bool:
    """Whether the quotation states this date: as its display writes it, which G7 has found
    there, or in any other form. One in figures that reads two ways, "03/04/2015", states none."""
    return readings(display) == (dated,) or dated in dates_in(normalise(quote))


def states_number(quote: str, forms: list[str], *, cells: bool) -> bool:
    """Whether the quotation states a number, printed in one of these `forms`, by itself. The
    `cells` of a table's row stand a space apart: "14 200" is two numbers there, where a sentence
    may mean 14 200, and a minus may follow a number."""
    # An em dash with its spaces is no minus. A minus sign after a word is one, or the hyphen of
    # "IL-6": neither 6 nor -6.
    text = re.sub(r"(?<=\s)\N{EM DASH}(?=\s)", ";", quote.replace("\N{WAVE DASH}", "~"))
    text = re.sub(r"(?<=[A-Za-z\u00c0-\u04ff])\N{MINUS SIGN}", "\N{REPLACEMENT CHARACTER}", text)
    text = normalise(text)
    return any(_by_itself(text[: found.start()], found.group(), text[found.end():], cells)
               for form in forms for printed in _printed_forms(normalise(form))
               for found in re.finditer(_with_zeros(printed), text, re.IGNORECASE))  # fmt: skip


def _with_zeros(form: str) -> str:
    """The pattern of a number with the zeros a source may end it with: 14.3 is "14.30"."""
    if not re.fullmatch(r"[-+]?[0-9][0-9, ]*(\.[0-9]+)?", form):
        return re.escape(form)
    return re.escape(form) + ("0*" if "." in form else r"(?:\.0+(?![0-9]))?")


def _by_itself(before: str, stated: str, after: str, cells: bool) -> bool:
    if _numeral(before[-1:]) or _numeral(after.lstrip()[:1]):
        return False
    return (stated[0].isalpha() or stated[0] in _LIMIT or _may_follow(before, stated, cells)) and (
        not stated[-1].isdigit() or _may_precede(stated, after, cells))  # fmt: skip


def _numeral(char: str) -> bool:
    """A numeral that is no digit 0 to 9, which a pattern takes for a letter: that of "14½"."""
    return char != "" and not char.isascii() and unicodedata.category(char)[0] == "N"


def _may_follow(before: str, stated: str, cells: bool) -> bool:
    if not cells and re.match(r"[0-9]{3}(?![0-9])", stated) and re.search(
            r"(?<![0-9])(?<![0-9][.,])[0-9]{1,3} $", before):  # fmt: skip
        return False  # the end of "41 200"
    before = _SIGN.sub("", before)
    if _TURNED.search(before):
        return False
    if _BEFORE.search(before) or cells and _BEFORE_CELL.search(before):
        return True
    if stated[0] == "-":
        return _BEFORE_SIGNED.search(before) is not None
    return _BEFORE_UNSIGNED.search(before) is not None or (
        "." not in stated and _HYPHEN.search(before) is not None)  # fmt: skip


def _may_precede(stated: str, after: str, cells: bool) -> bool:
    if not cells and re.fullmatch(r"-?[0-9]{1,3}", stated) and re.match(
            r" [0-9]{3}(?![0-9])", after):  # fmt: skip
        return False  # the start of "41 200"
    if not cells and stated == "10" and re.match(r" [-+]?[0-9]", after):
        return False  # "10 -9", as a page's 10<sup>-9</sup> is read
    return bool(_AFTER.match(after) or "." in stated and _AFTER_DECIMALS.match(after))
