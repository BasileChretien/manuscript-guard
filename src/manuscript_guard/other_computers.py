"""A file the paper names on another computer is refused by its name, and never looked for.

On Windows, looking whether `//computer/share/x` is there signs in to that computer, and gives it
what it needs to try the person's password. A paper can come from somebody else, and its files
with it. So whatever reads a path out of one of them, `paper.yaml`, the manuscript, a record,
asks `other_computer` of the name before anything asks the disk: `exists` and `resolve` are looks
as much as opening is. A path the person typed on the command line is their own, and is not asked
about.

The name says it on every system, so that a paper is read the same on each. A link and a drive
letter are followed: they are of this computer. What a LaTeX text names for TeX to open is found by
`text/latex/elsewhere.py`. What still opens one is in Known gaps, "TeX opens a file on another
computer whose name it puts together".
"""

from __future__ import annotations

import re
from pathlib import PurePath

#: `//computer/share` with either slash, and `\??\`, which Windows takes for the start of one of
#: its own names as it does `\\?\`.
_COMPUTER = re.compile(r"(?:[\\/]{2}|\\\?\?\\)([^\\/]*)")
#: What TeX takes off a file's name wherever it stands: its quotes, and the braces that hold a name
#: with a dot in it, `{//computer/share/flow.chart}.png`. No computer's name holds either.
_TAKEN_OFF = str.maketrans("", "", '"{}')
#: A run of percent escapes, read as the UTF-8 they spell. By hand: a gate imports no network
#: module, `urllib` among them (`tests/test_review_plan.py`).
_PERCENT = re.compile(r"(?:%[0-9A-Fa-f]{2})+")


def _computer(named: str) -> str | None:
    """The computer in `//computer/share`, written with either slash; None in any other name."""
    found = _COMPUTER.match(named.translate(_TAKEN_OFF))
    return found[1].casefold() if found else None


def other_computer(named: str, root: PurePath) -> bool:
    """Whether `named` is on another computer than the paper at `root`, by its name alone.

    A paper kept on a shared drive is read there already, and may name files of that computer.
    `//?/` and `//./` begin Windows' other names for anything, a computer among them.
    """
    computer = _computer(named)
    return computer is not None and (computer in ("", "?", ".")
                                     or computer != _computer(str(root)))  # fmt: skip


def decoded(address: str) -> str:
    """`address` with its percent escapes read, as pandoc reads those of a picture's."""
    return _PERCENT.sub(
        lambda found: bytes.fromhex(found[0].replace("%", "")).decode("utf-8", errors="replace"),
        address,
    )


def picture_elsewhere(address: str, root: PurePath) -> bool:
    """Whether the address of a picture, as Markdown or pandoc gives it, is on another computer:
    a path, its percent escapes read, or a `file:` address that holds one. A web address with its
    scheme is no file, and pandoc asks for it as a browser does."""
    named = decoded(address)
    scheme, colon, rest = named.partition(":")
    if colon and scheme.lower() == "file":
        # `file://host/share`, `file:////host/share` and `file:\\host\share` each name one;
        # `file:///C:/x`, `file://localhost/x` and `file:/x` are of this computer.
        host = _computer(rest)
        if host in ("", "localhost"):
            rest = rest[2 + len(host) :]
        return other_computer(rest, root)
    return other_computer(named, root)


__all__ = ["decoded", "other_computer", "picture_elsewhere"]
