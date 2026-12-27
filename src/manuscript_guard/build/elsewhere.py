"""A document that places a picture on another computer is not made.

pandoc opens each picture itself, and opening `\\\\computer\\share\\x.png` on Windows signs in to
that computer (`other_computers.py`). `check` reads the pictures the manuscript names (G3,
`figure-on-another-computer`), and not each way Markdown has of naming one: a reference written
apart, an entity. So the build asks pandoc for its own reading of the text, which opens no
picture, and refuses before the run that would.

In a document built offline a picture on the web is refused by the same reading: pandoc would ask
its address for it (`offline.py`).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path, PurePath

from manuscript_guard.other_computers import picture_elsewhere
from manuscript_guard.said import say

#: How the address of a picture on another computer can begin, in any text: two slashes of either
#: kind, one or both escaped, with no word or scheme before them; `file:`; or an entity, which
#: can stand for any of these. A text with none places none, and pandoc is not asked.
_MAY_BEGIN_ONE = re.compile(
    r"(?<!\w)(?<!\w:)(?:[\\/]|%2f|%5c){2}|file:|&#?\w+;", re.IGNORECASE
)  # fmt: skip
_ON_THE_WEB = re.compile(r"https?:", re.IGNORECASE)
#: The settings pandoc takes from a text's own metadata, and opens a file for.
_OPENED = ("bibliography", "citation-abbreviations", "citation-style", "csl")


def refuse_elsewhere(text: str, root: PurePath, pandoc: str, *, settings: bool = False,
                     offline: bool = False) -> None:  # fmt: skip
    """Raise BuildError where `text`, as pandoc reads it, places a picture on another computer
    than the paper at `root`. With `settings`, for a text whose metadata nothing else has read,
    where that names a bibliography or a style there too. With `offline`, where it places a
    picture by a web address."""
    from manuscript_guard.build.document import BuildError
    from manuscript_guard.build.reading import _json

    may_place = "![" in text and (_MAY_BEGIN_ONE.search(text)
                                  or (offline and _ON_THE_WEB.search(text)))  # fmt: skip
    if not settings and not may_place:
        return
    read = _json(text, pandoc, Path(root))
    if read is None:
        return  # pandoc cannot read it: the build's own run stops there, and says so
    placed = list(dict.fromkeys(_pictures(read)))
    named = [one for one in placed if picture_elsewhere(one, root)]
    if settings:
        named += [one for key in _OPENED for one in _strings(read["meta"].get(key))
                  if picture_elsewhere(one, root)]  # fmt: skip
    if named:
        raise BuildError(
            f"the text names a file on another computer ({', '.join(named)}), and pandoc would "
            "open it there, which on Windows signs you in to that computer. The document is not "
            "built: copy the file into the project, beside the manuscript, and name it there"
        )
    fetched = [one for one in placed if _ON_THE_WEB.match(one)] if offline else []
    if fetched:
        raise BuildError(say(
            "the text places a picture from the web ({addresses}), and a document built offline "
            "is made with nothing fetched. The document is not built: save the picture in the "
            "project, beside the manuscript, and name it there", addresses=fetched))  # fmt: skip


def _pictures(tree: object) -> Iterator[str]:
    """The address of each picture in pandoc's reading of a text."""
    stack = [tree]
    while stack:
        item = stack.pop()
        if isinstance(item, list):
            stack.extend(reversed(item))
        elif isinstance(item, dict):
            if item.get("t") == "Image":
                yield item["c"][2][0]
            stack.extend(item.values())


def _strings(value: object) -> Iterator[str]:
    """The text of each setting pandoc read from a metadata block, a list of them each."""
    if not isinstance(value, dict):
        return
    if value.get("t") == "MetaList":
        for one in value["c"]:
            yield from _strings(one)
    elif value.get("t") == "MetaString":
        yield value["c"]
    elif value.get("t") == "MetaInlines":
        yield "".join(str(one.get("c")) if one.get("t") == "Str" else " " for one in value["c"])


__all__ = ["refuse_elsewhere"]
