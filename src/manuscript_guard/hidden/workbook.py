"""What an Excel workbook (.xlsx, .xlsm, .xltx, .xltm) holds that a person reading its sheets
does not see, and a model reading the file does (`read_workbook`).

An agency's tables and a co-author's workbook are read by agents, and none was screened: an
.xlsx was "not screened", an .xls taken for a Word document (Drug_Japan D47). So each sheet's
cells are read as Excel draws them, and what follows is reported, each with the words it
holds:

- **hidden**: a sheet hidden, or very hidden (which Excel's Unhide does not list), that holds
  values, said once with its values; a row or a column hidden, or of no height or width,
  that holds values, said once with its values; a cell whose number format shows nothing of
  its value (`;;;`); a note or a comment on a cell, which shows only where the pointer rests
  on it; and a defined name that holds a constant, words to a model or a zero-width
  character, with what it holds, which no cell shows;
- **background**: a cell's text too close in colour to its fill, or to the white of the sheet
  where it has none, a contrast ratio under 1.5 as in a Word document: its font's colour, a
  run's in rich text, or the colour its number format names (`[White]`). A font of automatic
  colour is black, as Excel draws it on any fill;
- **tiny**: a cell's text under 3 pt;
- **zero-width**, **to-a-model**: as in every text (`hidden.words`), in each cell, note and
  name; words to a model in a place said hidden are said with it.

A workbook's other defined names, which refer to cells or hold a formula, are counted in
one note, with how many refer to cells deleted (`#REF!`) and how many are Excel's own
(`_xlnm.`): in 36 workbooks of a project, every one of 1,016 places said was a defined name
(Drug_Japan D47; Basile, 2026-12-10, "Only telling ones").

A cell is said where it stands, `Sheet!A1`, a row as `Sheet!5:5` and a column as `Sheet!C:C`,
a sheet's name in quotes where it holds more than letters, digits, `_` and `.`. What is said
of a hidden sheet, row or column is not said again of its cells. The value of a cell is its
text, or the number it holds as the file writes it; a phonetic reading kept with Japanese
text (`rPh`) is not its text.

The file is read as every untrusted Office file is (`safexml`): no part with a DTD, none past
the size limits, two parts under one name refused; parts are found as the packaging
conventions name them (`hidden.package`). What is not read is in DESIGN.md, Known gaps.
"""

from __future__ import annotations

import colorsys
import re
import unicodedata
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from heapq import heappop, heappush
from pathlib import Path
from xml.etree import ElementTree as ET

from manuscript_guard.colour import RGB, contrast, hex_of
from manuscript_guard.findings import cut
from manuscript_guard.hidden.package import canonical, held_parts, relationships
from manuscript_guard.hidden.styles import WHITE, Theme, hex_colour
from manuscript_guard.hidden.word import (
    BACKGROUND,
    CONTRAST_BELOW,
    HIDDEN,
    PARAGRAPH_AT_MOST,
    QUOTED,
    READ_AT_MOST,
    TINY,
    TO_A_MODEL,
    ZERO_WIDTH,
    Hidden,
    Reading,
    quoted,
)
from manuscript_guard.hidden.words import printable, to_a_model_in, zero_width_in
from manuscript_guard.safexml import UnsafeDocument, open_archive, read_part

WORKBOOK = frozenset({".xlsx", ".xlsm", ".xltx", ".xltm"})
S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_THREADED = "{http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments}"
_R_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
#: The kinds of part that hold a sheet's cells: a worksheet, and an Excel 4.0 macro sheet.
_SHEET_KINDS = frozenset({"worksheet", "xlMacrosheet", "xlIntlMacrosheet"})
#: Text under this size, in points, is too small to read, as in a Word document.
TINY_BELOW = 3
BLACK: RGB = (0.0, 0.0, 0.0)
#: How a sheet's state hides it.
_STATES = {"hidden": "a hidden sheet, which the workbook's tabs do not show",
           "veryhidden": "a very hidden sheet, which Excel's Unhide does not list"}  # fmt: skip
#: The theme's colours by the number a cell's colour gives them: Excel counts the light
#: ones first ([MS-OI29500] 2.1.1657).
_THEME_SLOTS = ("lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4",
                "accent5", "accent6", "hlink", "folHlink")  # fmt: skip
#: Excel's palette of 64 colours, by the number an indexed colour gives them (ECMA-376 Part 1,
#: 18.8.27), where the workbook's styles name none of their own; 64 is the system's text
#: colour and 65 its window's.
_PALETTE_WRITTEN = (
    "000000 FFFFFF FF0000 00FF00 0000FF FFFF00 FF00FF 00FFFF 000000 FFFFFF FF0000 00FF00 "
    "0000FF FFFF00 FF00FF 00FFFF 800000 008000 000080 808000 800080 008080 C0C0C0 808080 "
    "9999FF 993366 FFFFCC CCFFFF 660066 FF8080 0066CC CCCCFF 000080 FF00FF FFFF00 00FFFF "
    "800080 800000 008080 0000FF 00CCFF CCFFFF CCFFCC FFFF99 99CCFF FF99CC CC99FF FFCC99 "
    "3366FF 33CCCC 99CC00 FFCC00 FF9900 FF6600 666699 969696 003366 339966 003300 333300 "
    "993300 993366 333399 333333"
)
_PALETTE = tuple(hex_colour(value) for value in _PALETTE_WRITTEN.split(" "))
_SYSTEM = {64: BLACK, 65: WHITE}
#: The colours a number format can name in brackets.
_FORMAT_COLOURS = {"black": BLACK, "white": WHITE, "red": (1.0, 0.0, 0.0),
                   "green": (0.0, 1.0, 0.0), "blue": (0.0, 0.0, 1.0),
                   "yellow": (1.0, 1.0, 0.0), "magenta": (1.0, 0.0, 1.0),
                   "cyan": (0.0, 1.0, 1.0)}  # fmt: skip
_NUMBER = re.compile(r"[0-9]{1,7}")
_DECIMAL = re.compile(
    r"[+-]?(?:[0-9]{1,12}(?:\.[0-9]{0,12})?|\.[0-9]{1,12})(?:[eE][+-]?[0-9]{1,3})?"
)
_CELL = re.compile(r"\$?([A-Za-z]{1,3})\$?([0-9]{1,7})")
#: A sheet's name Excel writes without quotes in a reference.
_PLAIN_NAME = re.compile(r"[^\W\d]\w*(?:\.\w+)*")
#: A condition in a number format, `[>100]`, which changes which section shows a value.
_CONDITION = re.compile(r"\[\s*[<>=]")
#: The most columns of a sheet, and how a hidden sheet's, row's or column's values are joined.
_COLUMNS = 16_384
_JOINED = " | "
#: What a defined name holds that is a constant: a number, a text in quotes, a truth value
#: or an array, which Excel's Name Manager shows and no cell does.
_CONSTANT = re.compile(
    r'=?\s*(?:[-+]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][-+]?[0-9]+)?%?|"(?:[^"]|"")*"'
    r"|TRUE|FALSE|\{[^{}]*\})\s*",
    re.IGNORECASE,
)
_GONE = "#REF!"
_OWN = "_xlnm."
_ON = frozenset({"1", "true", "on"})
#: What a section of a number format writes that is none of the value: text in quotes, a
#: character after `\\`, `_` (a space the width of the next) or `*` (it repeated to fill the
#: cell), and in brackets a colour, a condition or a locale, but not elapsed time (`[h]`).
_LITERAL = re.compile(r'"[^"]*"?|\\.|_.|\*.|\[(?![hms]+\])[^\]]*\]', re.IGNORECASE)
#: What shows something of a number: a digit's place, General, and the codes of a date and
#: a time, an era's and a weekday's among them (`ggge`, `aaa`); and of text, `@` or General.
_OF_A_NUMBER = re.compile(r"[0#?@]|general|[ymdhseagb]", re.IGNORECASE)
_OF_TEXT = re.compile(r"@|general", re.IGNORECASE)
#: The page the note Excel writes beside a threaded comment links to, for versions of Excel
#: that read no threads: "[Threaded comment]", a line of why with this link, then the
#: thread, each text after a label ("Comment:", "Reply:"), all in the language of the Excel
#: that wrote it.
_THREAD_LINK = "go.microsoft.com/fwlink/?linkid=870924"
_LINK = re.compile(re.escape(_THREAD_LINK), re.IGNORECASE)
#: The copy's heading, of at most 80 characters, and its line of why, of at most 400; neither
#: may hold a digit but the link's, nor a label (`Comment:`), of a word or two of at most 30
#: characters each, so that none carries a figure unsaid (round 2 of #1024).
_COPY_HEAD = re.compile(r"\s*\[(?P<heading>[^\]\n]{1,80})\]\s*\n(?P<why>[^\n]{1,400})(?:\n|$)")
_LABELLED = re.compile(r"[^\s\d:\uff1a]{1,30}(?: [^\s\d:\uff1a]{1,30})? ?[:\uff1a] ?")
_DIGIT = re.compile(r"\d")
#: A currency's sign a section writes in brackets, `[$¥-411]`, `[$USD]`; `[$-411]` writes none.
_CURRENCY = re.compile(r"\[\$([^\]-]*)")
#: How long a currency beside the dash of an Accounting nought may be: `kr.`, `CHF`, `Lekë`.
_CURRENCY_AT_MOST = 5


@dataclass(frozen=True)
class _Font:
    colour: RGB | None = None  # None: automatic, or not given
    size: float | None = None


@dataclass(frozen=True)
class _Format:
    """A cell's format: its number format's code, its font and its fill."""

    code: str = ""
    font: _Font = _Font()
    fill: RGB | None = None


@dataclass(frozen=True)
class _Look:
    formats: tuple[_Format, ...] = ()
    theme: Theme = field(default_factory=Theme)
    palette: tuple[RGB | None, ...] = _PALETTE

    def format(self, index: str | None) -> _Format:
        number = _index(index)
        return self.formats[number] if number < len(self.formats) else _Format()


#: A cell's text and its runs: each run's text and its own font, or None for the cell's.
_Rich = tuple[str, tuple[tuple[str, "_Font | None"], ...]]


@dataclass(frozen=True)
class _Sheet:
    """A sheet of the workbook: its name, how its state hides it, the part that holds its
    cells, or None for a chart sheet, and the path it names where the file has no part
    there."""

    name: str
    hides: str
    part: str | None
    missing: str = ""


@dataclass
class _Gathered:
    """The values of a hidden sheet, row or column, joined, and the rule of words to a
    model they hold."""

    where: str
    how: str
    part: str
    texts: list[str] = field(default_factory=list)
    length: int = 0
    model: str = ""

    def add(self, text: str) -> None:
        if self.length <= QUOTED:
            self.texts.append(text)
            self.length += len(text) + len(_JOINED)


@dataclass
class _Budget:
    """What is left of the XML read of one workbook, `READ_AT_MOST` in all, its styles, theme,
    shared strings, sheets and notes alike; and the parts of notes read, each once however
    often it is linked."""

    left: int = field(default_factory=lambda: READ_AT_MOST)
    seen: set[str] = field(default_factory=set)

    def charge(self, archive, name: str, unread: list[str]) -> bool:
        """Whether the part `name` is within what is left to read, which it is then charged
        to; one past it is listed in `unread`."""
        size = archive.getinfo(name).file_size
        if size > self.left:
            unread.append(f"{name}: past the {READ_AT_MOST // 1024 // 1024} MB of XML read")
            return False
        self.left -= size
        return True

    def once(self, archive, name: str, unread: list[str]) -> bool:
        """`charge` for a part not read before, and False for one that was."""
        if name in self.seen:
            return False
        self.seen.add(name)
        return self.charge(archive, name, unread)


def _index(value: str | None) -> int:
    """A number of a list a part names, nought where it names none."""
    value = (value or "").strip()
    return int(value) if _NUMBER.fullmatch(value) else 0


def _on(value: str | None) -> bool:
    return (value or "").strip().casefold() in _ON


def _decimal(value: str | None) -> float | None:
    """A number as the file writes it, or None where it is none: by its pattern, never by
    `float` alone, which reads `nan`, `inf` and digits of any length."""
    value = (value or "").strip()
    return float(value) if _DECIMAL.fullmatch(value) else None


def _tinted(rgb: RGB, tint: str | None) -> RGB:
    """A colour with Excel's tint: towards white where it is above nought, towards black
    where it is below, applied to its HSL lightness (ECMA-376 Part 1, 18.8.19)."""
    amount = _decimal(tint)
    if not amount:
        return rgb
    amount = max(-1.0, min(1.0, amount))
    hue, light, saturation = colorsys.rgb_to_hls(*rgb)
    light = light * (1 + amount) if amount < 0 else light * (1 - amount) + amount
    return colorsys.hls_to_rgb(hue, light, saturation)


def _colour(element: ET.Element | None, look: _Look) -> RGB | None:
    """A colour of a font or a fill (`CT_Color`), or None where it is automatic, not given
    or not read."""
    if element is None or _on(element.get("auto")):
        return None
    rgb: RGB | None = None
    index = (element.get("theme") or element.get("indexed") or "").strip()
    if (value := (element.get("rgb") or "").strip()) and len(value) in (6, 8):
        rgb = hex_colour(value[-6:])
    elif element.get("theme") is not None and _NUMBER.fullmatch(index):
        slot = int(index)
        rgb = look.theme.colours.get(_THEME_SLOTS[slot]) if slot < len(_THEME_SLOTS) else None
    elif element.get("indexed") is not None and _NUMBER.fullmatch(index):
        slot = int(index)
        rgb = look.palette[slot] if slot < len(look.palette) else _SYSTEM.get(slot)
    return None if rgb is None else _tinted(rgb, element.get("tint"))


def _font(element: ET.Element | None, look: _Look) -> _Font:
    if element is None:
        return _Font()
    size = element.find(f"{S}sz")
    return _Font(_colour(element.find(f"{S}color"), look),
                 None if size is None else _decimal(size.get("val")))  # fmt: skip


def _fill(element: ET.Element, look: _Look) -> RGB | None:
    """What a fill paints behind a cell's text: its colour where its pattern is solid."""
    pattern = element.find(f"{S}patternFill")
    if pattern is None or (pattern.get("patternType") or "none").strip() != "solid":
        return None
    return _colour(pattern.find(f"{S}fgColor"), look)


def _look(styles: ET.Element | None, theme: Theme) -> _Look:
    """The cell formats of a workbook's styles part, with their fonts and fills read."""
    look = _Look(theme=theme)
    if styles is None:
        return look
    own = styles.findall(f"{S}colors/{S}indexedColors/{S}rgbColor")
    if own:
        palette = tuple(hex_colour((one.get("rgb") or "")[-6:]) for one in own)
        look = _Look(theme=theme, palette=palette)
    codes = {int(code.get("numFmtId", "").strip()): code.get("formatCode") or ""
             for code in styles.iterfind(f"{S}numFmts/{S}numFmt")
             if _NUMBER.fullmatch(code.get("numFmtId", "").strip())}  # fmt: skip
    fonts = [_font(font, look) for font in styles.iterfind(f"{S}fonts/{S}font")]
    fills = [_fill(fill, look) for fill in styles.iterfind(f"{S}fills/{S}fill")]

    def at(items: list, value: str | None, default):
        number = _index(value)
        return items[number] if number < len(items) else default

    formats = tuple(
        _Format(codes.get(_index(xf.get("numFmtId")), ""), at(fonts, xf.get("fontId"), _Font()),
                at(fills, xf.get("fillId"), None))
        for xf in styles.iterfind(f"{S}cellXfs/{S}xf")
    )  # fmt: skip
    return _Look(formats, theme, look.palette)


def _rich(element: ET.Element | None, look: _Look) -> _Rich:
    """The text of a string (`si`, `is`, a comment's `text`) and its runs."""
    if element is None:
        return "", ()
    runs: list[tuple[str, _Font | None]] = []
    for child in element:
        if child.tag == f"{S}t":
            runs.append((child.text or "", None))
        elif child.tag == f"{S}r":
            properties = child.find(f"{S}rPr")
            runs.append(("".join(t.text or "" for t in child.iterfind(f"{S}t")),
                         None if properties is None else _font(properties, look)))  # fmt: skip
    return "".join(text for text, _ in runs), tuple(runs)


def _split(code: str) -> list[str]:
    """A number format's sections, split at each `;` outside quotes and brackets."""
    sections, current, quoted_, bracket, escaped = [], [], False, False, False
    for character in code:
        if escaped:
            escaped = False
        elif character == "\\" and not quoted_:
            escaped = True
        elif character == '"' and not bracket:
            quoted_ = not quoted_
        elif character == "[" and not quoted_:
            bracket = True
        elif character == "]" and not quoted_:
            bracket = False
        elif character == ";" and not (quoted_ or bracket):
            sections.append("".join(current))
            current = []
            continue
        current.append(character)
    return [*sections, "".join(current)]


def _section(code: str, value: str, kind: str) -> str | None:
    """The section of a number format that shows a cell's value, or None where the format
    leaves the value as it is: a number by its sign, text by the fourth section."""
    if not code or _CONDITION.search(code):
        return None
    sections = _split(code)
    if kind == "text":
        return sections[3] if len(sections) >= 4 else None
    number = _decimal(value) if kind == "number" else None
    if number is None:
        return None
    if len(sections) == 1:
        return sections[0]
    if len(sections) == 2:
        return sections[0] if number >= 0 else sections[1]
    return sections[0] if number > 0 else sections[1] if number < 0 else sections[2]


def _shows_nothing(section: str, kind: str = "number") -> bool:
    """Whether a section of a number format shows nothing of a cell's value: it writes no
    digit's place, General, or code of a date or a time, nor, for text, `@`: only text of its
    own, a space, a fill, brackets, or nothing (Excel 365, asked over COM, 2026-12-11: 412
    under `" "` shows a space, under `\\-` a dash, under `[$-409]` nothing, under `[h]`
    9888)."""
    bare = _LITERAL.sub("", section)
    return not (_OF_TEXT if kind == "text" else _OF_A_NUMBER).search(bare)


def _printed(section: str) -> str:
    """The text a section of a number format writes of its own: what it quotes or escapes,
    what it fills the cell with (`*`), a currency's sign in brackets, and its other characters
    as they stand; not the space a `_` leaves, a colour, a condition or a locale."""
    pieces, at = [], 0
    for literal in _LITERAL.finditer(section):
        piece = literal.group()
        pieces.append(section[at : literal.start()])
        at = literal.end()
        if piece[0] == '"':
            pieces.append(piece[1:].removesuffix('"'))
        elif piece[0] in "\\*":
            pieces.append(piece[1:])
        elif piece[0] == "[":
            pieces += _CURRENCY.findall(piece)[:1]
    pieces.append(section[at:])
    return "".join(pieces)


def _a_currency(text: str) -> bool:
    """Whether `text` may be a currency written beside a dash: of at most `_CURRENCY_AT_MOST`
    characters, each a letter, a currency's sign or a stop (`¥`, `kr`, `kr.`, `zł`, `R$`,
    `USD`), or nothing."""
    return len(text) <= _CURRENCY_AT_MOST and all(
        c == "." or unicodedata.category(c).startswith("L") or unicodedata.category(c) == "Sc"
        for c in text
    )


def _writes_a_zero(section: str, value: str, kind: str) -> bool:
    """Whether a section shows a number of nought as Excel's Accounting format writes it: one
    dash, a currency beside it or not, as a sign, in letters or as a code (`_ * "-"_ `,
    `_ "¥"* "-"_ `, `_-* "-"\\ "kr"_-`, `_-[$USD] * "-"_-`), which hides nothing. Nothing at
    all in its place (`;;;`, `""`), the space a `_` leaves, two dashes, or any other text, a
    figure among them (`"412"`, `"- 412"`), still hides the nought (rounds 2 and 3 of #1024;
    Basile, 2026-12-12)."""
    if kind != "number" or _decimal(value) != 0:
        return False
    written = "".join(_printed(section).split())
    if written.count("-") != 1:
        return False
    before, after = written.split("-")
    return not (before and after) and _a_currency(before + after)


def _format_colour(section: str | None) -> RGB | None:
    for named in re.findall(r"\[([A-Za-z]+)\]", section or ""):
        if (colour := _FORMAT_COLOURS.get(named.casefold())) is not None:
            return colour
    return None


def _column_number(letters: str) -> int:
    number = 0
    for letter in letters.upper():
        number = number * 26 + ord(letter) - 64
    return number


def _letters(number: int) -> str:
    letters = ""
    while number > 0:
        number, rest = divmod(number - 1, 26)
        letters = chr(65 + rest) + letters
    return letters


def _named(name: str) -> str:
    """A sheet's name as a reference writes it: in quotes where Excel puts it in them."""
    if _PLAIN_NAME.fullmatch(name) and not _CELL.fullmatch(name):
        return name
    return "'" + name.replace("'", "''") + "'"


def _value(cell: ET.Element, strings: list[_Rich], look: _Look) -> tuple[str, _Rich, str]:
    """A cell's value as text, its runs, and whether it is a number, text or else."""
    kind = (cell.get("t") or "n").strip()
    value = cell.find(f"{S}v")
    written = "" if value is None else value.text or ""
    if kind == "s":
        index = int(written) if _NUMBER.fullmatch(written.strip()) else len(strings)
        rich = strings[index] if index < len(strings) else ("", ())
        return rich[0], rich, "text"
    if kind == "inlineStr":
        rich = _rich(cell.find(f"{S}is"), look)
        return rich[0], rich, "text"
    if kind == "b":
        written = {"1": "TRUE", "0": "FALSE"}.get(written.strip(), written)
    elif kind == "str":
        return written, (written, ((written, None),)), "text"
    return written, (written, ((written, None),)), "number" if kind == "n" else kind


@dataclass(frozen=True)
class _Columns:
    """A sheet's hidden columns as runs, each of columns hidden one way: where each run
    starts, in order, where it ends, and how. Kept as runs, so that reading them costs what
    the `<col>` elements cost, not the columns they span (round 1 of #1024)."""

    starts: tuple[int, ...] = ()
    ends: tuple[int, ...] = ()
    hows: tuple[str, ...] = ()

    def get(self, column: int, default: str | None = None) -> str | None:
        """How `column` is hidden, or `default` where it is not."""
        at = bisect_right(self.starts, column) - 1
        return self.hows[at] if at >= 0 and column <= self.ends[at] else default


def _hidden_columns(root: ET.Element) -> _Columns:
    """The columns a sheet's `<col>` elements hide, the first that names a column saying how
    where several do."""
    spans: list[tuple[int, int, str]] = []
    for column in root.iterfind(f"{S}cols/{S}col"):
        low, high = (column.get(end, "").strip() for end in ("min", "max"))
        if not (_NUMBER.fullmatch(low) and _NUMBER.fullmatch(high)):
            continue
        if _on(column.get("hidden")):
            how = "a hidden column"
        elif _decimal(column.get("width")) == 0:
            how = "a column of no width"
        else:
            continue
        if int(low) <= min(int(high), _COLUMNS):
            spans.append((int(low), min(int(high), _COLUMNS), how))
    return _runs(spans)


def _runs(spans: list[tuple[int, int, str]]) -> _Columns:
    """`spans` (first, last, how) as runs that do not overlap, the earlier span saying how
    where two do, and runs side by side hidden alike as one: each point where a span opens
    or closes is visited once, with the spans open there kept by their order."""
    opening = sorted(range(len(spans)), key=lambda n: spans[n][0])
    points = sorted({low for low, _high, _how in spans} | {high + 1 for _low, high, _how in spans})
    open_: list[int] = []
    starts: list[int] = []
    ends: list[int] = []
    hows: list[str] = []
    following = 0
    for at, point in enumerate(points[:-1]):
        while following < len(opening) and spans[opening[following]][0] <= point:
            heappush(open_, opening[following])
            following += 1
        while open_ and spans[open_[0]][1] < point:
            heappop(open_)
        if not open_:
            continue
        how, end = spans[open_[0]][2], points[at + 1] - 1
        if hows and hows[-1] == how and ends[-1] == point - 1:
            ends[-1] = end
        else:
            starts.append(point)
            ends.append(end)
            hows.append(how)
    return _Columns(tuple(starts), tuple(ends), tuple(hows))


def _row_hides(row: ET.Element) -> str:
    if _on(row.get("hidden")):
        return "a hidden row"
    if _on(row.get("customHeight")) and _decimal(row.get("ht")) == 0:
        return "a row of no height"
    return ""


def _unseen(rich: _Rich, value: str, kind: str, form: _Format) -> list[tuple[int, int, str, str]]:
    """The spans of a cell's text kept from sight: start, end, kind and how, two runs kept
    alike one span."""
    text, runs = rich
    section = _section(form.code, value, kind)
    if (section is not None and _shows_nothing(section, kind)
            and not _writes_a_zero(section, value, kind)):  # fmt: skip
        return [(0, len(text), HIDDEN, f"hidden by its number format {form.code!r}")]
    named = _format_colour(section)
    behind, called = (form.fill, "its fill") if form.fill is not None else (WHITE, "the sheet")
    spans: list[tuple[int, int, str, str]] = []
    at = 0
    for piece, own in runs:
        end = at + len(piece)
        colour = named or (own.colour if own and own.colour else form.font.colour) or BLACK
        size = own.size if own and own.size is not None else form.font.size
        unseen = None
        if piece.strip() and contrast(colour, behind) < CONTRAST_BELOW:
            unseen = (BACKGROUND, f"{hex_of(colour)} text on {called} ({hex_of(behind)})")
        elif piece.strip() and size is not None and size < TINY_BELOW:
            unseen = (TINY, f"{size:g} pt")
        if unseen and spans and spans[-1][2:] == unseen and not text[spans[-1][1] : at].strip():
            spans[-1] = (spans[-1][0], end, *unseen)
        elif unseen:
            spans.append((at, end, *unseen))
        at = end
    return spans


def _cell_items(rich: _Rich, kind: str, form: _Format, where: str, part: str) -> list[Hidden]:
    """What a cell in a row, a column and a sheet that show keeps from sight, and the words
    to a model it holds: said with the span they stand in, else as printed."""
    text = rich[0]
    spans = _unseen(rich, text, kind, form)
    items = [Hidden(unseen, where, quoted(text[start:end]), how, part)
             for start, end, unseen, how in spans]  # fmt: skip
    for spot in to_a_model_in(text):
        inside = next((n for n, (start, end, *_rest) in enumerate(spans)
                       if start < spot.end and spot.start < end), None)  # fmt: skip
        if inside is None:
            items.append(Hidden(TO_A_MODEL, where, quoted(spot.said), spot.why, part,
                                printed=True, model=spot.rule))  # fmt: skip
        elif not items[inside].model:
            items[inside] = replace(items[inside], model=spot.rule)
    return items


def _sheet_items(root: ET.Element, sheet: _Sheet, part: str, look: _Look,
                 strings: list[_Rich], unread: list[str]) -> list[Hidden]:  # fmt: skip
    """What one sheet's cells hide (see the module's docstring): a hidden sheet, row or
    column said once with its values, else each cell by its format."""
    name = _named(sheet.name)
    columns = _hidden_columns(root)
    gathered: dict[tuple[str, str], _Gathered] = {}
    found: list[Hidden] = []
    row_number = 0
    for row in root.iterfind(f"{S}sheetData/{S}row"):
        written = (row.get("r") or "").strip()
        row_number = int(written) if _NUMBER.fullmatch(written) else row_number + 1
        row_hides = _row_hides(row)
        column = 0
        for cell in row.iterfind(f"{S}c"):
            reference = _CELL.fullmatch((cell.get("r") or "").strip())
            column = _column_number(reference.group(1)) if reference else column + 1
            text, rich, kind = _value(cell, strings, look)
            letters = _letters(column)
            where = f"{name}!{letters}{row_number}"
            if not text.strip():
                continue
            if len(text) > PARAGRAPH_AT_MOST:
                unread.append(f"{part}: {where}, more than {PARAGRAPH_AT_MOST} characters")
                continue
            column_hides = columns.get(column)
            key = ((f"the sheet {name}", sheet.hides) if sheet.hides
                   else (f"{name}!{row_number}:{row_number}", row_hides) if row_hides
                   else (f"{name}!{letters}:{letters}", column_hides) if column_hides
                   else None)  # fmt: skip
            if key is None:
                found += _cell_items(rich, kind, look.format(cell.get("s")), where, part)
            else:
                kept = gathered.setdefault(key, _Gathered(*key, part))
                kept.add(text)
                kept.model = kept.model or next((spot.rule for spot in to_a_model_in(text)), "")
            found += [Hidden(ZERO_WIDTH, where, quoted(spot.said), spot.why, part)
                      for spot in zero_width_in(text)]  # fmt: skip
    said = [Hidden(HIDDEN, kept.where, quoted(_JOINED.join(kept.texts)), kept.how, part,
                   model=kept.model) for kept in gathered.values()]  # fmt: skip
    return said + found


def _zero_widths(text: str, where: str, part: str) -> list[Hidden]:
    """The zero-width characters inside the words of `text`, each said at `where`."""
    return [Hidden(ZERO_WIDTH, where, quoted(spot.said), spot.why, part)
            for spot in zero_width_in(text)]  # fmt: skip


def _unprinted(text: str, where: str, how: str, part: str) -> list[Hidden]:
    """A place no reader of the sheets sees, said with its words, and the zero-width
    characters inside them."""
    if not text.strip():
        return []
    if len(text) > PARAGRAPH_AT_MOST:
        return [Hidden(HIDDEN, where, quoted(cut(text, QUOTED)), how, part)]
    model = next((spot.rule for spot in to_a_model_in(text)), "")
    return [Hidden(HIDDEN, where, quoted(text), how, part, model=model),
            *_zero_widths(text, where, part)]  # fmt: skip


def _excel_s_copy(note: str, thread: Sequence[str]) -> bool:
    """Whether a note is the copy Excel writes of the thread on its cell, for versions of
    Excel that read no threads (`_THREAD_LINK`): a heading in brackets, a line that links
    Microsoft's page, and the thread's texts in its order, each after a label of a word or
    two, and nothing more; nor any words to a model, nor a digit but the link's in the
    heading, that line or a label (`_COPY_HEAD`). The heading and the labels are in the
    language of the Excel that wrote it, so they are known by their place, not their words
    (round 1 of #1024: every note on a cell a thread is on was taken for this copy).
    `thread` holds the thread's texts with their spaces folded; the note is read once along
    its length, however long the thread (round 2 of #1024: the thread's whole pattern was
    built and matched for each note)."""
    head = _COPY_HEAD.match(note)
    if not thread or head is None:
        return False
    why = head["why"]
    link = _LINK.search(why)
    if link is None or _DIGIT.search(f"{head['heading']} {why[: link.start()]} "
                                     f"{why[link.end() :]}"):  # fmt: skip
        return False
    rest, at = " ".join(note[head.end() :].split()), 0
    for text in thread:
        label = _LABELLED.match(rest, at)
        if label is None or not rest.startswith(text, label.end()):
            return False
        at = label.end() + len(text)
        if rest.startswith(" ", at):
            at += 1
    return at == len(rest) and not to_a_model_in(note)


def _notes(archive, held: dict[str, str], part: str, name: str, look: _Look,
           unread: list[str], budget: _Budget) -> list[Hidden]:  # fmt: skip
    """The comments and notes on a sheet's cells: each threaded comment, and each note but
    the copy Excel writes beside a thread (`_excel_s_copy`), whose zero-width characters
    are said. A part of them is read once, however often this sheet or another links it, and
    charged to `budget`."""
    found: list[Hidden] = []
    threads: dict[str, list[str]] = {}
    links = relationships(archive, held, part)
    for wanted in ("threadedComment", "comments"):
        for _id, kind, path in links:
            target = held.get(canonical(path))
            if kind != wanted or target is None or not budget.once(archive, target, unread):
                continue
            try:
                root = read_part(archive, target)
            except UnsafeDocument as exc:
                unread.append(f"{target}: {exc}")
                continue
            if wanted == "threadedComment":
                notes = [(one.get("ref") or "", (one.findtext(f"{_THREADED}text") or ""))
                         for one in root.iter(f"{_THREADED}threadedComment")]  # fmt: skip
                how = "a comment on the cell, which shows only where its thread is opened"
            else:
                notes = [(one.get("ref") or "", _rich(one.find(f"{S}text"), look)[0])
                         for one in root.iter(f"{S}comment")]  # fmt: skip
                how = "a note on the cell, which shows only where the pointer rests on it"
            for reference, text in notes:
                cell = reference.strip().upper()
                where = f"{name}!{printable(cell)}"
                if wanted == "threadedComment":
                    threads.setdefault(cell, []).append(" ".join(text.split()))
                elif _excel_s_copy(text, threads.get(cell, ())):
                    found += _zero_widths(text, where, target)
                    continue
                found += _unprinted(text, where, how, target)
    return found


def _sheets(workbook: ET.Element, links: dict[str, tuple[str, str]],
            held: dict[str, str]) -> list[_Sheet]:  # fmt: skip
    found: list[_Sheet] = []
    for sheet in workbook.iterfind(f"{S}sheets/{S}sheet"):
        kind, path = links.get(sheet.get(_R_ID) or "", ("", ""))
        state = (sheet.get("state") or "visible").strip().casefold()
        part = held.get(canonical(path)) if kind in _SHEET_KINDS else None
        missing = path if kind in _SHEET_KINDS and part is None else ""
        found.append(_Sheet(sheet.get("name") or "", _STATES.get(state, ""), part, missing))
    return found


def telling(name: str, text: str) -> bool:
    """Whether a defined name is said: it holds a constant, words to a model or a
    zero-width character. Any other refers to cells or holds a formula, and is counted. One
    past what is read of a text is said, as a cell past it is named, and is not read."""
    if len(text) > PARAGRAPH_AT_MOST:
        return True
    return bool(_CONSTANT.fullmatch(text) or to_a_model_in(text) or zero_width_in(text)
                or zero_width_in(name))  # fmt: skip


def counted(names: list[tuple[str, str]]) -> str:
    """The note of the defined names not said, `names` [name, what it holds] each: how many,
    how many refer to cells deleted, and how many are Excel's own."""
    if not names:
        return ""
    many = len(names) > 1
    gone = sum(_GONE in text.upper() for _name, text in names)
    own = sum(name.startswith(_OWN) and _GONE not in text.upper() for name, text in names)
    parts = [f"{gone} of them {_GONE}" if many else _GONE] if gone else []
    parts += [f"{own} Excel's own ({_OWN})" if many else f"Excel's own ({_OWN})"] if own else []
    said = (f"{len(names)} defined name{'s' if many else ''} not said, which refer"
            f"{'' if many else 's'} to cells or hold{'' if many else 's'} a formula")  # fmt: skip
    return said + (": " + ", ".join(parts) if parts else "")


def _names(workbook: ET.Element, sheets: list[_Sheet], part: str,
           notes: list[str]) -> list[Hidden]:  # fmt: skip
    """Each defined name that `telling` says, with what it holds; the rest counted in a
    note added to `notes`."""
    found: list[Hidden] = []
    others: list[tuple[str, str]] = []
    for defined in workbook.iterfind(f"{S}definedNames/{S}definedName"):
        name = defined.get("name") or ""
        if not (defined.text or "").strip():
            continue
        if not telling(name, defined.text or ""):
            others.append((name, defined.text or ""))
            continue
        local = (defined.get("localSheetId") or "").strip()
        scope = (f" of the sheet {_named(sheets[int(local)].name)}"
                 if _NUMBER.fullmatch(local) and int(local) < len(sheets) else "")  # fmt: skip
        how = "a defined name, which no cell shows"
        if _on(defined.get("hidden")):
            how += ", hidden from the Name Manager"
        found += _unprinted(defined.text or "", f"the defined name {printable(name)}{scope}",
                            how, part)  # fmt: skip
    if others:
        notes.append(counted(others))
    return found


def _optional(archive, name: str | None, unread: list[str],
              budget: _Budget) -> ET.Element | None:  # fmt: skip
    if name is None or not budget.charge(archive, name, unread):
        return None
    try:
        return read_part(archive, name)
    except UnsafeDocument as exc:
        unread.append(f"{name}: {exc}")
        return None


def read_workbook(path: Path) -> Reading:
    """What `path`, an Excel workbook, holds that a person reading its sheets does not see
    (see the module's docstring). Raises `UnsafeDocument` where it cannot be read as a
    workbook is, or where a part that holds its cells or their text cannot."""
    with open_archive(path) as archive:
        held = held_parts([info.filename for info in archive.infolist()], path.name, "Excel")
        main = next((link for _id, kind, link in relationships(archive, held, "")
                     if kind == "officeDocument"), "xl/workbook.xml")  # fmt: skip
        if canonical(main) not in held:
            raise UnsafeDocument(f"{path.name}: its workbook, {main}, is not in it")
        main = held[canonical(main)]
        workbook = read_part(archive, main)
        if workbook.tag != f"{S}workbook":
            # A workbook in the Strict form, which Excel opens, is not read as one that
            # hides nothing, as a Word document in that form is not.
            return Reading(path, (), (printable(
                f"{main}: it opens with {workbook.tag}, not an element Excel's workbook is "
                "read from here (a workbook in the Strict form, or no workbook of Excel's)"),))
        return _read(path, archive, held, main, workbook)


def _read(path: Path, archive, held: dict[str, str], main: str, workbook: ET.Element) -> Reading:
    unread: list[str] = []
    notes: list[str] = []
    links = {rid: (kind, link) for rid, kind, link in relationships(archive, held, main)}
    named = {kind: held.get(canonical(link)) for kind, link in reversed(links.values())}
    budget = _Budget()
    theme = Theme.read(_optional(archive, named.get("theme"), unread, budget), None)
    look = _look(_optional(archive, named.get("styles"), unread, budget), theme)
    strings_part = named.get("sharedStrings")
    strings = ([] if strings_part is None or not budget.charge(archive, strings_part, unread)
               else [_rich(item, look)
                     for item in read_part(archive, strings_part).iterfind(f"{S}si")])
    sheets = _sheets(workbook, links, held)
    found: list[Hidden] = []
    for sheet in sheets:
        if sheet.part is None:
            if sheet.missing:
                unread.append(f"the sheet {_named(sheet.name)}: its part, {sheet.missing}, is "
                              "not in it")  # fmt: skip
            continue
        if not budget.charge(archive, sheet.part, unread):
            continue
        root = read_part(archive, sheet.part)
        found += _sheet_items(root, sheet, sheet.part, look, strings, unread)
        found += _notes(archive, held, sheet.part, _named(sheet.name), look, unread, budget)
    found += _names(workbook, sheets, main, notes)
    return Reading(path, tuple(found), tuple(printable(why) for why in unread),
                   notes=tuple(printable(note) for note in notes))  # fmt: skip
