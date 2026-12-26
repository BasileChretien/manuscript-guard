"""Which script of the analysis writes a file of the paper's text, read from the script's words.

What is typed in a file that a script writes is lost at that script's next run. No script says
which files it writes, so this reads the calls that name the file. A file is said to be a
script's only where the call is one known to write and the path in it is the file's whole path,
from the project's folder or from the script's own. A guess there would keep the author out of
their own paper, which costs more than the warning: every other script that names the file, but
for one that reads it, is given beside it instead, for the front end to say.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Iterator
from dataclasses import dataclass, field

#: Calls that put a path together, looked through to the one they stand in.
_PATH = re.compile(
    r"(?:.*[.:])?(?:file\.path|here|join|joinpath|\w*Path|normalizePath|path|str|)")
#: Calls that write the file named first in them, and those that write the one named second.
_FIRST = re.compile(r"(?:.*[.:])?(?:sink|ggsave|savefig|to_\w+|write_(?:text|bytes))")
_SECOND = re.compile(
    r"(?:.*[.:])?(?:write(?:Lines|RDS|[._]\w+)?|save(?:RDS|_\w+)|gtsave|file\.(?:copy|rename)"
    r"|copy(?:file|2)?|move)")  # fmt: skip
#: Calls that write only where the file is given by name, `cat("Table 1", file = "S1.md")`.
_NAMED = re.compile(r"(?:.*[.:])?(?:cat|print|capture\.output|write\w*|dump|export\w*|save\w*)")
_A_PATH = {"file", "con", "path", "filename", "fname", "to", "dst", "buf", "path_or_buf"}
_OPENS = re.compile(r"(?:.*[.:])?(?:open|file|gzfile)")
_READS = re.compile(r"(?:.*[.:])?(?:read\w*|fread|scan|source|exists|isfile|is_file)")
_GIVEN = re.compile(r"\s*([\w.]+)\s*=(?!=)")
_CALLED = re.compile(r"[\w.:]*$")
_PIPED = re.compile(r"(?:\|>|%>%)\s*$")
#: What stands before a string that is the next part of a path: the parts before it.
_ARGUMENTS = re.compile(r"""(?:(?:"[^"\n]*"|'[^'\n]*')\s*,\s*)+$""")
_DIVIDED = re.compile(r"""(?:(?:"[^"\n]*"|'[^'\n]*')\s*\)*\s*/\s*)+$""")
_STRING = re.compile(r""""([^"\n]*)"|'([^'\n]*)'""")
#: A line that goes on to the next, by its last character before a comment, and how many such
#: lines are read.
_GOES_ON = re.compile(r"(?:[,(\[{=/+|~\\]|<-|%>%|\|>)\s*(?:#.*)?$")
_LINES = 40
#: After the file's name: the mode it is opened with, and what is asked of its `Path`.
_MODE = (r"""["'](?:\s*\)){%d}(?:\s*,[^()]*?)?\s*,\s*(?:(?:mode|open)\s*=\s*)?"""
         r"""["']([rwaxbt+U]+)["']""")  # fmt: skip
_METHOD = re.compile(
    r"""["'][\s)]*\)\s*\.\s*(\w+)\s*\(\s*(?:mode\s*=\s*)?(?:["']([rwaxbt+U]*)["'])?""")
_ASKED = re.compile(r"write_\w+|read_\w+|open|exists|is_file|stat")


@dataclass
class _Call:
    """A bracket still open: the call it is of, where what is in it starts, and where the
    argument being read does, with how many are before it."""

    name: str
    start: int
    argument: int
    before: int = 0
    piped: bool = field(default=False)


def script_of(code: dict[str, str], file: str) -> tuple[str, bool] | None:
    """The script of `code`, by its path from the project's folder, that names `file`, and
    whether it is seen to write it: one that is, or else the first that names it other than to
    read it. None where no script does."""
    from manuscript_guard.gates.software import code_of

    names = None
    last = file.rpartition("/")[2]
    for script, text in code.items():
        if last not in text:
            continue
        for lines in code_of(script, text).values():
            for whole, writes in _named(lines, script, file):
                if whole and writes:
                    return script, True
                if writes is not False:
                    names = names or script
    return None if names is None else (names, False)


def _named(code: str, script: str, file: str) -> Iterator[tuple[bool, bool | None]]:
    """For each place where `code` names `file`: whether by its whole path, and whether it is
    written there, or read (False), or neither is known (None)."""
    last = re.escape(file.rpartition("/")[2])
    for found in re.finditer(rf"""["']((?:[^"'\n]*[/\\])?{last})(?=["'])""", code):
        start = _statement(code, found.start())
        before = code[start : found.start()]
        calls = _open_calls(before)
        if calls is None:  # in a comment, or in the words of another string
            continue
        path = _joined(before, calls, found.group(1))
        beside = posixpath.join(posixpath.dirname(script), path)
        whole = file in (posixpath.normpath(path), posixpath.normpath(beside))
        if whole or _ends_alike(path, file):
            yield whole, _writes(before, calls, code[found.end() : found.end() + 400])


def _statement(code: str, at: int) -> int:
    """Where the statement that holds `at` starts, as far as its lines say that they go on."""
    start = code.rfind("\n", 0, at) + 1
    for _ in range(_LINES):
        above = code.rfind("\n", 0, max(start - 1, 0)) + 1
        if start == 0 or not _GOES_ON.search(code[above : start - 1]):
            break
        start = above
    return start


def _open_calls(text: str) -> list[_Call] | None:
    """The calls still open at the end of `text`, the innermost last, or None where its end is
    in a comment or in a string."""
    calls: list[_Call] = []
    at, quote = 0, ""
    while at < len(text):
        char = text[at]
        if quote:
            if char == "\\":
                at += 1
            elif char == quote or char == "\n":
                quote = ""
        elif char in "\"'":
            quote = char
        elif char == "#":
            end = text.find("\n", at)
            if end < 0:
                return None
            at = end
        elif char in "([{":
            called = _CALLED.search(text[:at].rstrip(" ")) if char == "(" else None
            name = called.group(0) if called else ""
            piped = bool(called and _PIPED.search(text[: called.start()]))
            calls.append(_Call(name, at + 1, at + 1, piped=piped))
        elif char in ")]}" and calls:
            calls.pop()
        elif char == "," and calls:
            calls[-1].argument, calls[-1].before = at + 1, calls[-1].before + 1
        at += 1
    return None if quote else calls


def _joined(before: str, calls: list[_Call], name: str) -> str:
    """The path whose last part is the string `name`: with the parts divided from it by `/`, or
    given before it to a call that puts a path together."""
    parts = _DIVIDED.search(before)
    if parts is None and calls and calls[-1].name and _PATH.fullmatch(calls[-1].name):
        parts = _ARGUMENTS.search(before, calls[-1].start)
    given = [one or other for one, other in _STRING.findall(parts.group(0))] if parts else []
    return re.sub(r"[/\\]+", "/", "/".join([*given, name]))


def _ends_alike(path: str, file: str) -> bool:
    """Whether `path` may be `file`, named from another folder or by a longer path."""
    said = [part for part in path.split("/") if part not in ("", ".", "..")]
    parts = file.split("/")
    both = min(len(said), len(parts))
    return said[-both:] == parts[-both:]


def _to_write(mode: str | None) -> bool:
    """Whether a file opened with `mode` can be written, which one opened with none cannot."""
    return bool(set(mode or "") & set("wax+"))


def _writes(before: str, calls: list[_Call], after: str) -> bool | None:
    """Whether the call a file's name stands in writes the file, or reads it, or None."""
    method = _METHOD.match(after)
    if method and _ASKED.fullmatch(method.group(1)):
        return method.group(1).startswith("write_") or _to_write(method.group(2))
    call = next((one for one in reversed(calls) if not _PATH.fullmatch(one.name)), None)
    if call is None:
        return None
    if _OPENS.fullmatch(call.name):
        mode = re.match(_MODE % (len(calls) - 1 - calls.index(call)), after)
        if mode is None and not call.name.endswith("open"):
            return None  # R's `file("S1.md")`: whether it is read is said elsewhere
        return _to_write(mode and mode.group(1))
    if _READS.fullmatch(call.name):
        return False
    given = _GIVEN.match(before, call.argument)
    if given:
        writes = _FIRST, _SECOND, _NAMED
        by_name = given.group(1) in _A_PATH and any(one.fullmatch(call.name) for one in writes)
        return True if by_name else None
    place = call.before + call.piped
    if _FIRST.fullmatch(call.name) and call.before == 0:
        return True
    return True if _SECOND.fullmatch(call.name) and place == 1 else None


__all__ = ["script_of"]
