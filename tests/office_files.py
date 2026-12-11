"""Office 97-2003 files for the tests, written here byte by byte: a compound file ([MS-CFB],
version 3, sectors of 512 bytes) whose root holds the streams named, and storages holding
streams of their own, each stream empty. What a reader of the directory needs is all it
holds: no program could open one as a document."""

from __future__ import annotations

import struct

_SIGNATURE = bytes.fromhex("d0cf11e0a1b11ae1")
_FREE, _END, _FAT, _NONE = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFF
_STORAGE, _STREAM, _ROOT = 1, 2, 5
_SECTOR = 512


def _entry(name: str, kind: int, right: int = _NONE, child: int = _NONE) -> bytes:
    written = (name + "\x00").encode("utf-16-le")
    return (written.ljust(64, b"\x00") + struct.pack("<HBB", len(written), kind, 1)
            + struct.pack("<III", _NONE, right, child) + bytes(36)
            + struct.pack("<III", _END, 0, 0))  # fmt: skip


def _siblings(names: list[tuple[str, int, list[str]]], first: int) -> list[tuple]:
    """The entries of a storage's children from number `first`, each the right sibling of
    the one before, a storage's own children after them all."""
    rows, below, after = [], [], first + len(names)
    for at, (name, kind, inside) in enumerate(names):
        right = first + at + 1 if at + 1 < len(names) else _NONE
        rows.append((name, kind, right, after if inside else _NONE))
        if inside:
            below += _siblings([(one, _STREAM, []) for one in inside], after)
            after += len(inside)
    return rows + below


def compound_file(*streams: str, storages: dict[str, list[str]] | None = None) -> bytes:
    """A compound file whose root holds `streams`, and `storages`, each with its streams."""
    children = [(name, _STREAM, []) for name in streams]
    children += [(name, _STORAGE, inside) for name, inside in (storages or {}).items()]
    rows = [("Root Entry", _ROOT, _NONE, 1 if children else _NONE), *_siblings(children, 1)]
    directory = b"".join(_entry(*row) for row in rows)
    directory += bytes(-len(directory) % _SECTOR)
    count = len(directory) // _SECTOR
    fat = [_FAT] + [n + 2 for n in range(count - 1)] + [_END]
    fat_sector = struct.pack(f"<{_SECTOR // 4}I", *(fat + [_FREE] * (_SECTOR // 4 - len(fat))))
    header = (
        _SIGNATURE + bytes(16) + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + bytes(6)
        + struct.pack("<IIIIIIIII", 0, 1, 1, 0, 4096, _END, 0, _END, 0)
        + struct.pack("<109I", 0, *([_FREE] * 108))
    )  # fmt: skip
    return header + fat_sector + directory
