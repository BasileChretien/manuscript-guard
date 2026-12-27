"""Which script of the analysis writes a file of the paper's text, read from the script's words.

What is typed in a file that a script writes is lost at that script's next run, and no script
says which files it writes. A rule that guesses closes an author's own file for one script and
says nothing of the next one, which writes over it, so this one guesses nothing. A file is said
to be a script's in one form only: a statement of the script itself, in no function, condition or
loop, calls one of a few functions known to write a file anew, and gives it the file's whole path
in one string, and the script names the file nowhere else, since it may then read it and write it
back with what was typed in it. Any other script whose words hold the file's name, or that copies
files and names its folder, is given beside the file for the front end to say, whether it writes
the file, reads it or only speaks of it. A name too many costs a sentence, and one too few costs
the text.
"""

from __future__ import annotations

import ast
import json
import posixpath
import re
import unicodedata
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from manuscript_guard.python_source import parsed

#: The most characters of a script that are read for a statement: a longer one, which holds data
#: for the most part, is only searched for the file's name.
_LONGEST = 200_000
#: And the most of all the scripts together that are read so, at each request: a parser takes a
#: second for each `_LONGEST` of data.
_READ = 5_000_000
#: The places in the scripts where a name is tried, some ten seconds of them. A paper has a few
#: thousand; past this the scripts that are left are not searched.
_PLACES = 10_000_000
#: A script that copies or moves files, whose words may hold a folder and not what goes into it.
_COPIES = re.compile(r"(?<![a-z])(?:copy|move|rename)")
#: The methods by which a pandas table writes itself, and the calls of `shutil` that write the
#: file they are given second.
_TABLES = {"to_markdown", "to_latex", "to_string"}
_COPIED = {"copy", "copy2", "copyfile", "move"}

#: A comment of R's, or what stands between two marks of its own: a string, over as many lines
#: as it has, a name between backticks, an operator. Each one ends at the end of the text at the
#: latest, so that no reading of it is tried again from another place.
_R_WORDS = re.compile(
    r"""(?P<comment>\#[^\n]*)
    |(?<![\w.])[rR](?P<mark>["'])(?P<dashes>-*)
       (?:\(.*?(?:\)(?P=dashes)(?P=mark)|\Z)
         |\[.*?(?:\](?P=dashes)(?P=mark)|\Z)
         |\{.*?(?:\}(?P=dashes)(?P=mark)|\Z))
    |"(?:[^"\\]|\\.)*(?:"|\\?\Z)
    |'(?:[^'\\]|\\.)*(?:'|\\?\Z)
    |`[^`]*(?:`|\Z)
    |%[^%\n]*%""",
    re.VERBOSE | re.DOTALL,
)
#: What begins a statement of R that may go on at the next line with no sign of it.
_R_BEGINS = re.compile(r"\b(?:if|else|for|while|repeat|function)\b|\\")
_R_GIVEN = r"[\w.$:]+(?:\([\w.$:=,\ ]*\))?"
#: A line of R that is one whole statement and writes the file whose path ends it.
_R_WRITES = re.compile(
    rf"""\s*(?:
      (?:readr::)?(?:writeLines|write_lines|write)\(\s*{_R_GIVEN}\s*,\s*(?:(?:con|file)\s*=\s*)?
     |{_R_GIVEN}\s*(?:\|>|%>%)\s*(?:readr::)?(?:writeLines|write_lines)\(\s*
     |cat\(\s*{_R_GIVEN}\s*,\s*file\s*=\s*
     |sink\(\s*
    )(?:"([^"\n]*)"|'([^'\n]*)')\s*\)\s*(?:\#.*)?""",
    re.VERBOSE,
)


@dataclass(frozen=True)
class _Name:
    """What finds the name of a file of the text in a script's words, in small letters."""

    #: The name as a script may type it.
    typed: tuple[str, ...]
    #: Each of those as a name of its own, and not the end of a longer one.
    whole: re.Pattern[str]
    #: The same where the words before it do not put it in another folder: `results/S1.md`.
    here: re.Pattern[str]
    #: The folder it is in, the last of them, or nothing.
    folder: str


class _Enough(Exception):
    """Names were tried at as many places as they are at one request."""


class _Places:
    """Where names stand in the scripts, up to so many places in all. Each is looked for as plain
    letters: a notebook holds its pictures, megabytes of letters that a pattern would be tried at
    one by one, for each file of the text and at each request."""

    def __init__(self, most: int) -> None:
        self._left = most

    def of(self, starts: Iterable[str], words: str) -> Iterator[int]:
        for start in starts:
            at = words.find(start)
            while at >= 0:
                self._left -= 1
                if self._left < 0:
                    raise _Enough
                yield at
                at = words.find(start, at + 1)


def scripts_of(
    code: dict[str, str], files: Iterable[str]
) -> tuple[dict[str, tuple[str, bool]], list[str]]:
    """For each of `files` that a script of `code` names, that script, by its path from the
    project's folder, and whether it is seen to write the file: one that is, or else one that
    names it, and of several the first by its name, whatever the order of `code`. And the scripts
    that were not looked through, or not read for what they write, since those before them took
    all that a request is given."""
    parts = {file: [part.lower() for part in file.split("/") if part not in ("", "..")]
             for file in files}  # fmt: skip
    names = {file: _name(folders, last) for file, (*folders, last) in parts.items()}
    folders = {file: tuple(own[:-1]) for file, own in parts.items()}
    into = {own: _into(own) for own in folders.values() if own}
    found: dict[str, tuple[bool, str]] = {}
    unread: list[str] = []
    places, read = _Places(_PLACES), 0

    def stands(pattern: re.Pattern[str], starts: Iterable[str], words: str) -> bool:
        """Whether `pattern`, which begins with one of `starts`, is found in `words`."""
        return any(pattern.match(words, at) for at in places.of(starts, words))

    for script, text in code.items():
        words = text.lower()
        try:
            copies = stands(_COPIES, ("copy", "move", "rename"), words)
            reached = {own for own, folder in into.items() if copies and stands(folder, own, words)}
            held = [file for file, name in names.items()
                    if stands(name.whole, name.typed, words) or folders[file] in reached]
            written: set[str] = set()
            if held and _says_what_it_writes(script, text):
                read += len(text)
                if read <= _READ:
                    written = set(_written(script, text))
                else:
                    unread.append(script)
            # Named a second time, it may be read and written back, with what was typed in it.
            writes = {file for file in held
                      if file in written and _named_once(names[file], words, places)}
        except _Enough:
            unread += list(code)[list(code).index(script):]
            break
        for file in held:
            said = file not in writes, script
            found[file] = min(found.get(file, said), said)
    return {file: (script, not only) for file, (only, script) in found.items()}, unread


def _named_once(name: _Name, words: str, places: _Places) -> bool:
    """Whether `name.here` is found once in `words`. It is tried only where the name stands, from
    each place that what comes before the name may begin at."""
    ends = set()
    for at in places.of(name.typed, words):
        begins, folder = {at}, at
        while folder and words[folder - 1] in "/\\":
            folder -= 1
        if folder < at:
            variable = folder
            while variable and (words[variable - 1].isalnum() or words[variable - 1] == "_"):
                variable -= 1
            begins |= {folder - 1, folder - 2, folder - len(name.folder), variable - 1}
        found = (name.here.match(words, begin) for begin in begins if begin >= 0)
        ends |= {one.end() for one in found if one and one.end() > at}
    return len(ends) == 1


def _name(folders: list[str], last: str) -> _Name:
    """What finds the file called `last` in `folders`, however its letters are typed."""
    typed = {unicodedata.normalize(form, last) for form in ("NFC", "NFD")}
    typed |= {json.dumps(name)[1:-1] for name in typed}  # as an escape, and in a notebook
    names = "|".join(re.escape(name) for name in sorted(typed))
    # What may stand for this file's folder: its own name, a variable's, or none that is said.
    folder = "|".join([r"[^\w/\\-]", "%s", r"\$\w+",
                       *(rf"(?<!\w){re.escape(one)}" for one in folders[-1:])])  # fmt: skip
    return _Name(
        tuple(sorted(typed)),
        re.compile(rf"(?:(?<!\w)|(?<=\\[nrt]))(?:{names})(?!\w)"),
        re.compile(rf"(?:(?:{folder})[/\\]+|(?<![\w/\\])|(?<=\\[nrt]))(?:{names})(?!\w)"),
        "".join(folders[-1:]),
    )


def _into(folders: tuple[str, ...]) -> re.Pattern[str]:
    """What finds a string that ends in one of `folders`, with nothing put after it, or that
    goes on with a name yet to be filled in: `f"manuscript/{name}"`."""
    ends = "|".join(re.escape(folder) for folder in folders)
    return re.compile(rf"""(?<!\w)(?:{ends})
        (?:[/\\]*["'](?!\s*[,/]\s*["'])|[/\\]+[^"'\n/\\]*[{{%$])""", re.VERBOSE)  # fmt: skip


def _says_what_it_writes(script: str, text: str) -> bool:
    """Whether `script` is one whose statements are read. A chunk of R Markdown or Quarto may be
    one that is shown and not run."""
    return len(text) <= _LONGEST and not script.lower().endswith((".rmd", ".qmd"))


def _written(script: str, text: str) -> Iterator[str]:
    """The files `script` is seen to write, each by its path from the project's folder, taken as
    said from there and from the script's own."""
    from manuscript_guard.gates.software import PYTHON, code_of

    for language, lines in code_of(script, text).items():
        for path in _python(lines) if language == PYTHON else _r(lines):
            said = path.replace("\\", "/")
            yield posixpath.normpath(said)
            yield posixpath.normpath(posixpath.join(posixpath.dirname(script), said))


# ------------------------------------------------------------------------------- Python


def _python(code: str) -> Iterator[str]:
    try:
        tree = parsed(code)
    except (SyntaxError, ValueError):
        return
    yield from _statements(tree.body)


def _statements(body: list[ast.stmt]) -> Iterator[str]:
    """The files written by the statements that always run: those of the script itself, and
    those under a `with`."""
    for one in body:
        if isinstance(one, ast.With):
            for item in one.items:
                yield from _chain(item.context_expr)
            yield from _statements(one.body)
        elif isinstance(one, (ast.Expr, ast.Assign)):
            yield from _chain(one.value)


def _chain(node: ast.expr | None) -> Iterator[str]:
    """The files written by the calls `node` is made of, `open("a.md", "w").write(text)`, and by
    none that is only given to one of them."""
    while isinstance(node, ast.Call):
        path = _target(node)
        if path is not None:
            yield path
        node = node.func.value if isinstance(node.func, ast.Attribute) else None


def _target(call: ast.Call) -> str | None:
    """The path of the file `call` writes anew, where the call is one known to and the path is
    a string."""
    called = call.func
    if any(isinstance(one, ast.Starred) for one in call.args):
        return None
    if isinstance(called, ast.Name):
        return _given(call, 0, "file") if called.id == "open" and _anew(call, 1) else None
    if not isinstance(called, ast.Attribute):
        return None
    name, on = called.attr, called.value
    if name in ("write_text", "write_bytes") or (name == "open" and _anew(call, 0)):
        path = isinstance(on, ast.Call) and _dotted(on.func) in ("Path", "pathlib.Path")
        return _given(on, 0, None) if path and len(on.args) == 1 else None
    if name in _TABLES and len(call.args) < 2 and _argument(call, 1, "mode") is None:
        return _given(call, 0, "buf")
    return _given(call, 1, "dst") if name in _COPIED and _dotted(on) == "shutil" else None


def _dotted(node: ast.expr) -> str:
    """A name, or a name's attribute, as it is written; nothing for any other expression."""
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
        return f"{node.value.id}.{node.attr}"
    return node.id if isinstance(node, ast.Name) else ""


def _argument(call: ast.Call, place: int, name: str | None) -> ast.expr | None:
    if len(call.args) > place:
        return call.args[place]
    return next((one.value for one in call.keywords if name and one.arg == name), None)


def _given(call: ast.Call, place: int, name: str | None) -> str | None:
    """The string `call` is given at `place`, or by `name`; None where it is no string."""
    given = _argument(call, place, name)
    held = given.value if isinstance(given, ast.Constant) else None
    return held if isinstance(held, str) else None


def _anew(call: ast.Call, place: int) -> bool:
    """Whether `call` opens its file to write it anew, by the mode it is given."""
    return "w" in (_given(call, place, "mode") or "")


# ------------------------------------------------------------------------------------ R


def _r(code: str) -> Iterator[str]:
    """The files written by the lines that are a whole statement of the script itself."""
    masked = _R_WORDS.sub(lambda found: (" " if found["comment"] else "_") * len(found[0]), code)
    at = depth = 0
    goes_on = begun = False
    for line in masked.split("\n"):
        end = at + len(line)
        if words := line.strip():
            if depth == 0:
                found = None if goes_on else _R_WRITES.fullmatch(code, at, end)
                if found:
                    yield found[1] if found[1] is not None else found[2]
                begun = False
            begun = begun or _R_BEGINS.search(words) is not None
            goes_on = begun and words[-1] != "}"
        at = end + 1
        depth += sum(map(line.count, "([{")) - sum(map(line.count, ")]}"))
        if depth < 0:
            return


__all__ = ["scripts_of"]
