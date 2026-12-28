"""What a file holds once Codex has applied a patch to it, worked out before it has.

Codex hands a hook the text of its `apply_patch`, not the file it leaves. A rule that reads the
patch's lines alone cannot tell which entry of a list a line is of: `why:` under `nothing_found`
was taken for the reason a topic is left out (round 1 of #1212). So the patch is applied here to a
copy, as Codex applies it (codex-rs/apply-patch, `streaming_parser.rs`, `file_update.rs` and
`seek_sequence.rs`, read 2026-12-21), and the rule compares the two texts.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from manuscript_guard.hooks_base import (
    _HEREDOC_OPENERS,
    _PATCH_ADD,
    _PATCH_BEGIN,
    _PATCH_DELETE,
    _PATCH_END,
    _PATCH_EOF,
    _PATCH_MOVE,
    _PATCH_UPDATE,
)

_CONTEXT = "@@ "
#: Typographic dashes, quotes and spaces, which Codex reads as the plain ones where no line of the
#: file is the patch's as it stands.
_PLAIN = str.maketrans(
    {chr(code): "-" for code in (*range(0x2010, 0x2016), 0x2212)}
    | {chr(code): "'" for code in range(0x2018, 0x201C)}
    | {chr(code): '"' for code in range(0x201C, 0x2020)}
    | {chr(code): " " for code in (0x00A0, *range(0x2002, 0x200B), 0x202F, 0x205F, 0x3000)}
)
#: How a line of the file is compared with the patch's, each tried through the file in turn.
_READINGS: tuple[Callable[[str], str], ...] = (
    str, str.rstrip, str.strip, lambda line: line.strip().translate(_PLAIN),
)  # fmt: skip


class NotApplied(ValueError):
    """The patch does not fit the file, or is no patch: Codex refuses it too."""


@dataclass
class _Chunk:
    """The lines a chunk finds and those it writes in their place, context lines in both."""

    context: str | None = None
    old: list[str] = field(default_factory=list)
    new: list[str] = field(default_factory=list)
    at_end: bool = False


@dataclass
class _Change:
    """What a patch does to one file: `kind` is the marker that opens it."""

    kind: str
    name: str
    moved: str | None = None
    written: list[str] = field(default_factory=list)
    chunks: list[_Chunk] = field(default_factory=list)


def text_after(patch: str, path: Path, base: Path) -> str | None:
    """What `path` holds once `patch`, whose names are relative to `base`, is applied: "" where
    it is deleted or moved away. None where the patch does not fit the files it names, and where
    `path` is none of them."""
    target = path.resolve()
    texts: dict[Path, str | None] = {}

    def text_of(one: Path) -> str:
        if one not in texts:
            texts[one] = one.read_text(encoding="utf-8", errors="replace") if one.is_file() else ""
        return texts[one] or ""

    touched = False
    try:
        for change in _changes(patch):
            at = (base / change.name).resolve()
            to = (base / change.moved).resolve() if change.moved else at
            if target not in (at, to):
                continue
            touched = True
            if change.kind == _PATCH_UPDATE:
                text = _applied(text_of(at), change.chunks)
                texts[at] = None
                texts[to] = text
            else:
                texts[at] = "".join(f"{line}\n" for line in change.written)
    except NotApplied:
        return None
    return text_of(target) if touched else None


def _changes(patch: str) -> list[_Change]:
    """The files a patch changes, in its order, with what it says of each."""
    lines = [line.removesuffix("\r") for line in patch.strip().split("\n")]
    if len(lines) >= 4 and lines[0] in _HEREDOC_OPENERS and lines[-1].endswith("EOF"):
        lines = lines[1:-1]
    if lines[0].strip() != _PATCH_BEGIN:
        raise NotApplied(lines[0])
    changes: list[_Change] = []
    for line in lines[1:]:
        updating = bool(changes) and changes[-1].kind == _PATCH_UPDATE
        header = line.rstrip() if updating else line.strip()
        if header == _PATCH_END:
            return changes
        kind = next((one for one in (_PATCH_ADD, _PATCH_DELETE, _PATCH_UPDATE)
                     if header.startswith(one)), None)  # fmt: skip
        if kind is not None:
            changes.append(_Change(kind, header[len(kind) :]))
        elif updating:
            _line_of_an_update(changes[-1], line, header)
        elif changes and changes[-1].kind == _PATCH_ADD and line.startswith("+"):
            changes[-1].written.append(line[1:])
        elif not header.startswith("*** Environment ID:"):
            raise NotApplied(line)
    raise NotApplied("the patch does not end")


def _line_of_an_update(change: _Change, line: str, header: str) -> None:
    """One line of what a patch says of a file it updates, taken in."""
    if not change.chunks and change.moved is None and header.startswith(_PATCH_MOVE):
        change.moved = header[len(_PATCH_MOVE) :]
        return
    if header == _CONTEXT.strip() or header.startswith(_CONTEXT):
        change.chunks.append(_Chunk(header[len(_CONTEXT) :] or None))
        return
    if not change.chunks:
        change.chunks.append(_Chunk())
    chunk = change.chunks[-1]
    if header == _PATCH_EOF:
        chunk.at_end = True
    elif line[:1] in ("", " "):
        chunk.old.append(line[1:])
        chunk.new.append(line[1:])
    elif line[0] == "-":
        chunk.old.append(line[1:])
    elif line[0] == "+":
        chunk.new.append(line[1:])
    else:
        raise NotApplied(line)


def _applied(text: str, chunks: list[_Chunk]) -> str:
    """`text` with each chunk's lines written where those it names stand, one after the other; a
    chunk that names none is written at the end."""
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    placed: list[tuple[int, int, list[str]]] = []
    at = 0
    for chunk in chunks:
        if chunk.context is not None:
            at = _found(lines, [chunk.context], at) + 1
        if not chunk.old:
            placed.append((len(lines), 0, chunk.new))
            continue
        old, new = chunk.old, chunk.new
        try:
            start = _found(lines, old, at, at_end=chunk.at_end)
        except NotApplied:
            # An empty last line stands for the end of the file.
            if old[-1] or len(old) == 1:
                raise
            old, new = old[:-1], new[:-1] if new and not new[-1] else new
            start = _found(lines, old, at, at_end=chunk.at_end)
        placed.append((start, len(old), new))
        at = start + len(old)
    for start, size, new in sorted(placed, key=lambda one: one[0], reverse=True):
        lines[start : start + size] = new
    return "".join(f"{line}\n" for line in lines)


def _found(lines: list[str], wanted: list[str], start: int, *, at_end: bool = False) -> int:
    """Where `wanted` stands in `lines`, from `start` on: as it is, then with the space around
    each line aside, then with its dashes and quotes plain."""
    last = len(lines) - len(wanted)
    for read in _READINGS:
        sought = [read(line) for line in wanted]
        for at in range(max(start, last) if at_end else start, last + 1):
            if [read(line) for line in lines[at : at + len(wanted)]] == sought:
                return at
    raise NotApplied("\n".join(wanted))


__all__ = ["NotApplied", "text_after"]


def _patch_lines(patch: str, path: Path, base: Path) -> tuple[list[str], list[str]]:
    """The lines a patch removes from `path` and the lines it adds to it."""
    removed: list[str] = []
    added: list[str] = []
    mine = False
    for line in patch.replace("\r\n", "\n").split("\n"):
        header = line.strip()
        for marker in (_PATCH_ADD, _PATCH_UPDATE, _PATCH_DELETE, _PATCH_MOVE):
            if header.startswith(marker):
                named = (base / header[len(marker) :]).resolve()
                mine = named == path.resolve() and marker != _PATCH_DELETE
                break
        else:
            if mine and line.startswith("+"):
                added.append(line[1:])
            elif mine and line.startswith("-"):
                removed.append(line[1:])
    return removed, added
