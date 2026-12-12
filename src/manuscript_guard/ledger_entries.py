"""An entry of the ledger by itself: its text in `ledger.yaml`, and the digest of that text.

An analysis that reads three entries of the ledger to check its own output depends on those
three, and the whole file declared as its input made every result of it stale whenever any
entry was added (Drug_Japan D29). The emitter records the digest of each entry it reads
(`Emitter.literature`), and G1 compares each with the entry as it stands now. One reading
for both languages: R's `mg_ledger_entries` reads the text as this does, and
`tests/test_r_emitter.py` holds the two to the same digests.

An entry is an item of the block list under the top-level `entries:`, from its `-` to the
next item at its indentation or the end of the list, with the blank lines and the comment
lines after it left out, since they stand before the next entry and are its heading if
anything's. Its key is the `key:` of its own mapping: on the item's line, or on a line at
the mapping's indentation, so that a `key:` inside a quoted passage, which is indented
further, is not taken for it. The text is read with its line endings as LF and the spaces
at the end of each line left out; its bytes are digested as they are. A ledger written
otherwise, in flow style, has no entries to read here, and the emitter refuses to read one
from it rather than guess.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

_ENTRIES = re.compile(r"entries:[ \t]*(?:#.*)?")
_ITEM = re.compile(r"([ \t]*)-(?:[ \t]+|$)")
_KEY = re.compile(
    r"key:[ \t]*(?P<quote>[\"']?)(?P<key>[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*)(?P=quote)[ \t]*(?:#.*)?"
)


def _lead(line: str) -> int:
    return len(line) - len(line.lstrip(" \t"))


def _aside(line: str) -> bool:
    """A blank line or a comment's, which neither opens an entry nor closes the list."""
    return not line or line.lstrip(" \t").startswith("#")


def _items(lines: list[str]) -> list[tuple[int, int]]:
    """Where each item of the list under `entries:` begins and ends, as line indexes."""
    start = next((at for at, line in enumerate(lines) if _ENTRIES.fullmatch(line)), None)
    if start is None:
        return []
    items: list[tuple[int, int]] = []
    indent: int | None = None
    opened: int | None = None
    end = len(lines)
    for at in range(start + 1, len(lines)):
        line = lines[at]
        if _aside(line):
            continue
        item = _ITEM.match(line)
        if indent is None:
            if item is None:
                return []
            indent = len(item.group(1))
        if item is not None and len(item.group(1)) == indent:
            if opened is not None:
                items.append((opened, at))
            opened = at
        elif _lead(line) <= indent:
            end = at
            break
    if opened is not None:
        items.append((opened, end))
    return items


def _own(block: list[str]) -> list[str]:
    """An item's lines without the blank and comment lines after it, which stand before the
    next entry: a comment written above an entry, or a blank line, changes no other."""
    end = len(block)
    while end > 1 and _aside(block[end - 1]):
        end -= 1
    return block[:end]


def _key_of(block: list[str]) -> str | None:
    """The key of the entry `block` holds: its mapping's own `key:`."""
    item = _ITEM.match(block[0])
    assert item is not None
    content = block[0][item.end():]
    if content:
        column = item.end()
        found = _KEY.fullmatch(content)
        if found:
            return found.group("key")
    else:
        mapping = next((line for line in block[1:] if not _aside(line)), None)
        if mapping is None:
            return None
        column = _lead(mapping)
    for line in block[1:]:
        if _lead(line) == column and (found := _KEY.fullmatch(line[column:])):
            return found.group("key")
    return None


def entry_digests(text: str) -> dict[str, str]:
    """The SHA-256 of each entry's text, by its key; the first where a key is written twice,
    which G0 reports."""
    lines = [line.rstrip(" \t") for line in
             text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]  # fmt: skip
    digests: dict[str, str] = {}
    for opened, closed in _items(lines):
        block = _own(lines[opened:closed])
        key = _key_of(block)
        if key is None or key in digests:
            continue
        written = ("\n".join(block) + "\n").encode("utf-8", "surrogateescape")
        digests[key] = hashlib.sha256(written).hexdigest()
    return digests


def entry_digests_of(path: Path) -> dict[str, str]:
    """`entry_digests` of the file at `path`, read as bytes, so that a byte that is no UTF-8
    is digested as it is, as R digests it."""
    return entry_digests(path.read_bytes().decode("utf-8", "surrogateescape"))
