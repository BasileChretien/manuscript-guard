"""What an OLE compound file is, by the streams at its root.

Office 97-2003 saves a Word document (.doc), an Excel workbook (.xls) and a PowerPoint
presentation (.ppt) in one container, the compound file of [MS-CFB], and Office saves a
.docx, an .xlsx or a .pptx in it too once it has a password. The first eight bytes are the
same for all of them, so a compound file was taken for a Word document whatever it held, and
an .xls was said to be a .doc (Drug_Japan D47). What it holds is named by its streams: a
`WordDocument` stream is Word's, `Workbook` or `Book` Excel's, `PowerPoint Document`
PowerPoint's, and `EncryptedPackage` an Office file of the current format with a password
([MS-DOC] 2.1.1, [MS-XLS] 2.1.2, [MS-PPT] 2.1.1, [MS-OFFCRYPTO] 2.3.4.4).

The directory is read with the standard library alone: the header, the sectors that say
where the directory goes on (the FAT, found through the DIFAT), and the directory's own
entries, from the root storage down its tree of siblings. A stream inside a storage is not
the file's, for instance the workbook of an object embedded in a .doc. Each chain is
followed only as far as the file's sectors go, a sector seen twice ending it, and at most
`MAX_DIRECTORY_SECTORS` of the directory and `MAX_DIFAT_SECTORS` of the DIFAT are read.
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from pathlib import Path

from manuscript_guard.said import say

#: The first eight bytes of a compound file ([MS-CFB] 2.2, the header signature).
SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
#: The most sectors of the directory read: 4096 entries of 128 bytes at the smaller size.
MAX_DIRECTORY_SECTORS = 128
#: The most sectors of the DIFAT read: they name the sectors of the FAT of a file of 2 GB.
MAX_DIFAT_SECTORS = 256
#: The highest number a sector of the file can have; those above it end a chain or say
#: what a sector is used for ([MS-CFB] 2.1).
_LAST_SECTOR = 0xFFFFFFFA
#: A directory entry's kinds ([MS-CFB] 2.6.1, the object type).
_STREAM, _ROOT = 2, 5
_HEADER = 512
_ENTRY = 128

#: What a compound file is, by a stream at its root, in the order looked for: what it is
#: called, the program to open it in, and what to save it as.
KINDS = (
    ("worddocument", say("a Word 97-2003 document (.doc)"), "Word",
     say("a Word document (.docx)")),
    ("workbook", say("an Excel 97-2003 workbook (.xls)"), "Excel",
     say("an Excel workbook (.xlsx)")),
    ("book", say("an Excel 97-2003 workbook (.xls)"), "Excel", say("an Excel workbook (.xlsx)")),
    ("powerpoint document", say("a PowerPoint 97-2003 presentation (.ppt)"), "PowerPoint",
     say("a PowerPoint presentation (.pptx)")),
)  # fmt: skip
#: The stream an Office file of the current format is kept in once it has a password.
ENCRYPTED = "encryptedpackage"

_Read = Callable[[int, int], bytes]


def root_streams(source: Path | bytes) -> frozenset[str] | None:
    """The names of the streams at the root of the compound file `source`, its bytes or its
    path, in lower case; None where its header or its directory cannot be read."""
    if isinstance(source, bytes):
        return _streams(lambda at, size: source[at : at + size], len(source))
    try:
        with source.open("rb") as file:

            def read(at: int, size: int) -> bytes:
                file.seek(at)
                return file.read(size)

            return _streams(read, source.stat().st_size)
    except OSError:
        return None


def kind_of(streams: frozenset[str] | None) -> tuple[str, str, str] | None:
    """What a compound file of `streams` is, the program to open it in and what to save it
    as, by the first of `KINDS` among them; None where none is."""
    for stream, called, program, current in KINDS:
        if streams and stream in streams:
            return called, program, current
    return None


def _streams(read: _Read, length: int) -> frozenset[str] | None:
    header = read(0, _HEADER)
    if len(header) < _HEADER or not header.startswith(SIGNATURE):
        return None
    order, shift = struct.unpack_from("<HH", header, 0x1C)
    if order != 0xFFFE or shift not in (9, 12):
        return None
    size = 1 << shift
    sectors = max(0, length // size - 1)
    fat_count, directory_start = struct.unpack_from("<II", header, 0x2C)
    fat = _fat_sectors(read, header, size, sectors, fat_count)
    directory = _chain(read, directory_start, size, sectors, fat)
    if not directory:
        return None
    return _named_at_root(directory)


def _fat_sectors(read: _Read, header: bytes, size: int, sectors: int, count: int) -> list[int]:
    """The sectors that hold the FAT, as far as `count` of them: the first 109 named in the
    header, the rest in the DIFAT's own chain of sectors."""
    found = list(struct.unpack_from("<109I", header, 0x4C))
    sector, seen = struct.unpack_from("<I", header, 0x44)[0], set()
    per = size // 4
    while (len(found) < count and sector < sectors and sector not in seen
           and len(seen) < MAX_DIFAT_SECTORS):
        seen.add(sector)
        block = read((sector + 1) * size, size)
        if len(block) < size:
            break
        entries = struct.unpack(f"<{per}I", block)
        found += entries[:-1]
        sector = entries[-1]
    return found[:count]


def _chain(read: _Read, start: int, size: int, sectors: int, fat: list[int]) -> bytes:
    """The sectors of a chain from `start`, joined, as far as `MAX_DIRECTORY_SECTORS`."""
    per = size // 4
    blocks: list[bytes] = []
    sector, seen = start, set()
    while sector < sectors and sector not in seen and len(blocks) < MAX_DIRECTORY_SECTORS:
        seen.add(sector)
        block = read((sector + 1) * size, size)
        if len(block) < size:
            break
        blocks.append(block)
        index, at = divmod(sector, per)
        if index >= len(fat) or fat[index] > _LAST_SECTOR or fat[index] >= sectors:
            break
        entry = read((fat[index] + 1) * size + at * 4, 4)
        if len(entry) < 4:
            break
        sector = struct.unpack("<I", entry)[0]
    return b"".join(blocks)


def _named_at_root(directory: bytes) -> frozenset[str] | None:
    """The streams the root storage holds, found down its tree of siblings; None where the
    first entry is no root storage."""
    count = len(directory) // _ENTRY

    def entry(number: int) -> tuple[str, int, tuple[int, int, int]]:
        raw = directory[number * _ENTRY : (number + 1) * _ENTRY]
        named = min(struct.unpack_from("<H", raw, 0x40)[0], 64)
        name = raw[:named].decode("utf-16-le", errors="replace").rstrip("\x00")
        return name, raw[0x42], struct.unpack_from("<III", raw, 0x44)

    if count == 0 or entry(0)[1] != _ROOT:
        return None
    names: set[str] = set()
    stack, seen = [entry(0)[2][2]], set()
    while stack:
        number = stack.pop()
        if number >= count or number in seen:
            continue
        seen.add(number)
        name, kind, (left, right, _child) = entry(number)
        if kind == _STREAM:
            names.add(name.casefold())
        stack += [left, right]
    return frozenset(names)
