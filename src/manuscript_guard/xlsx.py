"""An Excel workbook's cell read, and sheets of text and numbers written, with the standard
library alone.

`trace` reads the cell a value names as its place (`cell_texts`), and writes its rows as a
workbook a co-author opens in Excel (`write_workbook`). Neither needs a dependency: an .xlsx
is a zip of XML parts, and what is read here is a cell's value, not its look.

The file is read as every untrusted Office file is (`safexml`): no part with a DTD, none past
the size limits. A sheet is found by its name in the workbook and its part through the
workbook's relationships. A cell's value is its text, a shared string or an inline one, its
runs joined and a phonetic reading kept with Japanese text (`rPh`) left out; or a number as
the file writes it, with the shortest form Python writes of it, "52.1" for
"52.100000000000001", and the whole number of one that has no fraction, "17" for "17.0".

`hidden/workbook.py`, of a pull request not merged when this was written (#1024), reads a
workbook's cells for what they hide, by the same conventions; the two could share a reader.
"""

from __future__ import annotations

import math
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from manuscript_guard.safexml import UnsafeDocument, open_archive, read_part

S = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_R_ID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
_OFFICE_DOCUMENT = "/officeDocument"
_REFERENCE = re.compile(r"\$?([A-Za-z]{1,3})\$?([0-9]{1,7})")
#: The most characters Excel keeps in a cell.
CELL_AT_MOST = 32_767
#: What XML 1.0 cannot hold, which a cell written here leaves out.
_NOT_XML = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


class WorkbookError(ValueError):
    """The workbook holds no such sheet or cell, or no value in it."""


# ------------------------------------------------------------------------------ reading


def cell_texts(path: Path, sheet: str, reference: str) -> list[str]:
    """The ways the cell `reference` of the sheet `sheet` of the workbook at `path` holds its
    value: its text, or a number as written and as Python writes it shortest. Raises
    `WorkbookError` where there is no such sheet, or the cell is empty, and `UnsafeDocument`
    where the file cannot be read as a workbook is."""
    wanted = _REFERENCE.fullmatch(reference)
    if wanted is None:
        raise WorkbookError(f"{reference} is no cell")
    column, row = _column_number(wanted.group(1)), int(wanted.group(2))
    with open_archive(path) as archive:
        names = set(archive.namelist())
        main = _main_part(archive, names)
        workbook = read_part(archive, main)
        links = _relationships(archive, names, main)
        part = None
        for element in workbook.iterfind(f"{S}sheets/{S}sheet"):
            if (element.get("name") or "") == sheet:
                part = links.get(element.get(_R_ID) or "")
                break
        else:
            raise WorkbookError(f"{path.name} has no sheet {sheet!r}")
        if part is None or part not in names:
            raise WorkbookError(f"{path.name}: the sheet {sheet!r} has no part in the file")
        found = _cell(read_part(archive, part), row, column)
        if found is None:
            raise WorkbookError(f"{sheet}!{reference} is empty")
        strings = _shared(archive, names, main) if found.get("t") == "s" else []
        texts = _value(found, strings)
    if not texts or not any(text.strip() for text in texts):
        raise WorkbookError(f"{sheet}!{reference} is empty")
    return texts


def _main_part(archive: zipfile.ZipFile, names: set[str]) -> str:
    """The workbook's part, as the package's relationships name it."""
    if "_rels/.rels" in names:
        for link in read_part(archive, "_rels/.rels").iterfind(f"{_REL}Relationship"):
            if (link.get("Type") or "").endswith(_OFFICE_DOCUMENT):
                target = _resolved("", link.get("Target") or "")
                if target in names:
                    return target
    if "xl/workbook.xml" in names:
        return "xl/workbook.xml"
    raise UnsafeDocument("it holds no workbook part")


def _resolved(folder: str, target: str) -> str:
    if target.startswith("/"):
        return posixpath.normpath(target.lstrip("/"))
    return posixpath.normpath(posixpath.join(folder, target))


def _relationships(archive: zipfile.ZipFile, names: set[str], part: str) -> dict[str, str]:
    """The targets of `part`'s relationships by their ids, as parts of the archive."""
    folder, name = posixpath.split(part)
    rels = posixpath.join(folder, "_rels", name + ".rels")
    if rels not in names:
        return {}
    return {link.get("Id") or "": _resolved(folder, link.get("Target") or "")
            for link in read_part(archive, rels).iterfind(f"{_REL}Relationship")}  # fmt: skip


def _shared(archive: zipfile.ZipFile, names: set[str], main: str) -> list[str]:
    """The workbook's shared strings, each as its text."""
    folder = posixpath.dirname(main)
    rels = posixpath.join(folder, "_rels", posixpath.basename(main) + ".rels")
    part = None
    if rels in names:
        for link in read_part(archive, rels).iterfind(f"{_REL}Relationship"):
            if (link.get("Type") or "").endswith("/sharedStrings"):
                part = _resolved(folder, link.get("Target") or "")
    if part is None or part not in names:
        return []
    return [_text(item) for item in read_part(archive, part).iterfind(f"{S}si")]


def _text(element: ET.Element | None) -> str:
    """The text of a string, `si` or `is`: its `t`, or its runs' joined; not its `rPh`."""
    if element is None:
        return ""
    parts = []
    for child in element:
        if child.tag == f"{S}t":
            parts.append(child.text or "")
        elif child.tag == f"{S}r":
            parts.extend(t.text or "" for t in child.iterfind(f"{S}t"))
    return "".join(parts)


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


def _cell(root: ET.Element, row: int, column: int) -> ET.Element | None:
    """The cell at `row` and `column` of a sheet: by its reference, or where a writer leaves
    references out, by its place after the row and the cell before it."""
    at_row = 0
    for each in root.iterfind(f"{S}sheetData/{S}row"):
        given = each.get("r") or ""
        at_row = int(given) if given.isdigit() else at_row + 1
        if at_row != row:
            continue
        at_column = 0
        for cell in each.iterfind(f"{S}c"):
            named = _REFERENCE.fullmatch(cell.get("r") or "")
            at_column = _column_number(named.group(1)) if named else at_column + 1
            if at_column == column:
                return cell
        return None
    return None


def _value(cell: ET.Element, strings: list[str]) -> list[str]:
    kind = (cell.get("t") or "n").strip()
    written = cell.findtext(f"{S}v") or ""
    if kind == "s":
        index = int(written) if written.strip().isdigit() else len(strings)
        return [strings[index]] if index < len(strings) else []
    if kind == "inlineStr":
        return [_text(cell.find(f"{S}is"))]
    if kind == "b":
        return [{"1": "TRUE", "0": "FALSE"}.get(written.strip(), written)]
    if kind != "n":
        return [written]
    return _number_forms(written.strip())


def _number_forms(written: str) -> list[str]:
    """A number cell's value as the file writes it, and as Python writes it shortest."""
    forms = [written]
    try:
        number = float(written)
    except ValueError:
        return forms
    if math.isfinite(number):
        forms.append(repr(number))
        if number.is_integer() and abs(number) < 1e16:
            forms.append(str(int(number)))
    return list(dict.fromkeys(form for form in forms if form))


# ------------------------------------------------------------------------------ writing

_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.'
    'relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
    '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.spreadsheetml.sheet.main+xml"/>'
    '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-'
    'officedocument.spreadsheetml.styles+xml"/>'
    "{strings}</Types>"
)  # fmt: skip
_SHEET_TYPE = ('<Override PartName="/xl/worksheets/sheet{at}.xml" ContentType="application/'
               'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')  # fmt: skip
_STRINGS_TYPE = ('<Override PartName="/xl/sharedStrings.xml" ContentType="application/'
                 'vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
                 )  # fmt: skip
_PACKAGE_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
    'relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
)
_WORKBOOK = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
    "<sheets>{sheets}</sheets></workbook>"
)
_WORKBOOK_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '{sheets}<Relationship Id="rId{styles}" Type="http://schemas.openxmlformats.org/'
    'officeDocument/2006/relationships/styles" Target="styles.xml"/>{strings}</Relationships>'
)
_SHEET_REL = ('<Relationship Id="rId{at}" Type="http://schemas.openxmlformats.org/'
              'officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{at}.xml"/>')
_STRINGS_REL = ('<Relationship Id="rId{at}" Type="http://schemas.openxmlformats.org/'
                'officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>')
#: The least styles part Excel opens a workbook with: one font, the two fills it reserves,
#: one border and one format of a cell.
_STYLES = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<fonts count="1"><font><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="2"><fill><patternFill patternType="none"/></fill>'
    '<fill><patternFill patternType="gray125"/></fill></fills>'
    '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
    '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
    '<cellXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/></cellXfs>'
    "</styleSheet>"
)  # fmt: skip
_SHEET_HEAD = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
               '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
               "<sheetData>")  # fmt: skip
#: What Excel refuses in a sheet's name, and how long a name it keeps.
_NOT_IN_A_SHEET_NAME = re.compile(r"[\[\]:*?/\\]")
SHEET_NAME_AT_MOST = 31
#: A fixed time for every member, so that the same rows write the same bytes.
_WHEN = (1980, 1, 1, 0, 0, 0)


def write_workbook(path: Path, sheets: dict[str, list[list[object]]], *,
                   inline: bool = False) -> None:  # fmt: skip
    """Write each of `sheets`, its name and its rows, as a sheet of an .xlsx at `path`: a
    whole number or a finite float as a number, None as an empty cell, anything else as its
    text. Text goes in the shared strings, as Excel writes it, or in each cell (`inline`); a
    character XML cannot hold is left out, and a cell is cut at the characters Excel keeps."""
    if not sheets:
        raise ValueError("a workbook has a sheet at the least")
    for name in sheets:
        if not name or len(name) > SHEET_NAME_AT_MOST or _NOT_IN_A_SHEET_NAME.search(name):
            raise ValueError(f"{name!r} is no name Excel gives a sheet")
    strings: dict[str, int] = {}
    parts: dict[str, str] = {}
    for at, rows in enumerate(sheets.values(), start=1):
        parts[f"xl/worksheets/sheet{at}.xml"] = _sheet_xml(rows, strings, inline)
    numbered = list(enumerate(sheets, start=1))
    types = "".join(_SHEET_TYPE.format(at=at) for at, _name in numbered)
    parts = {
        "[Content_Types].xml": _CONTENT_TYPES.format(
            strings=types + (_STRINGS_TYPE if strings else "")),
        "_rels/.rels": _PACKAGE_RELS,
        "xl/workbook.xml": _WORKBOOK.format(sheets="".join(
            f'<sheet name={quoteattr(name)} sheetId="{at}" r:id="rId{at}"/>'
            for at, name in numbered)),
        "xl/_rels/workbook.xml.rels": _WORKBOOK_RELS.format(
            sheets="".join(_SHEET_REL.format(at=at) for at, _name in numbered),
            strings=_STRINGS_REL.format(at=len(numbered) + 2) if strings else "",
            styles=len(numbered) + 1),
        "xl/styles.xml": _STYLES,
        **parts,
    }
    if strings:
        items = "".join(f'<si><t xml:space="preserve">{escape(text)}</t></si>' for text in strings)
        parts["xl/sharedStrings.xml"] = (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
            '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            f'count="{len(strings)}" uniqueCount="{len(strings)}">{items}</sst>'
        )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            archive.writestr(zipfile.ZipInfo(name, _WHEN), text.encode("utf-8"),
                             zipfile.ZIP_DEFLATED)  # fmt: skip


def _sheet_xml(rows: list[list[object]], strings: dict[str, int], inline: bool) -> str:
    body = [_SHEET_HEAD]
    for number, row in enumerate(rows, start=1):
        cells = [_written_cell(f"{_letters(column)}{number}", value, strings, inline)
                 for column, value in enumerate(row, start=1) if value is not None]  # fmt: skip
        body.append(f'<row r="{number}">' + "".join(cells) + "</row>")
    body.append("</sheetData></worksheet>")
    return "".join(body)


def _written_cell(where: str, value: object, strings: dict[str, int], inline: bool) -> str:
    number = isinstance(value, (int, float)) and not isinstance(value, bool)
    if number and (isinstance(value, int) or math.isfinite(value)):
        return f'<c r="{where}"><v>{value!r}</v></c>'
    text = _NOT_XML.sub("", str(value))[:CELL_AT_MOST]
    if inline:
        return (f'<c r="{where}" t="inlineStr"><is><t xml:space="preserve">{escape(text)}'
                "</t></is></c>")
    index = strings.setdefault(text, len(strings))
    return f'<c r="{where}" t="s"><v>{index}</v></c>'


__all__ = ["CELL_AT_MOST", "WorkbookError", "cell_texts", "write_workbook"]
