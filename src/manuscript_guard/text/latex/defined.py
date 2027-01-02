"""The commands a LaTeX paper defines for itself, and what each prints.

The reader (`mask.py`) does not know them: it leaves a command's name out and prints what its
braces hold, so `\\total{}` of `\\newcommand{\\total}{412}` prints nothing in any view. Here
each definition in the paper's own files is found, its packages' among them, and what it prints is
worked out where that is exact (`Commands.prints`):

- the command is defined once, or each time alike, and takes arguments in braces alone, or none;
- what it holds is text, inline maths as it is typed, other commands of the paper's that can be
  read so, and the few of LaTeX's that print their argument or nothing (`_PRINTS_IT`,
  `_PRINTS_NOTHING`).

Any other is given as it is typed, and nobody here says what it prints.

A definition in a comment or in an `\\iffalse` is none. One in the body of another definition is
not looked for, nor an environment's.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.text.latex.commands import SPACES, SYMBOLS
from manuscript_guard.text.latex.mask import _DEFINITION_COMMENT, read
from manuscript_guard.text.latex.structure import (
    _CONTROL,
    _DEFINES,
    _LET,
    _SPACE,
    Source,
    _closing,
    _next_brace,
)
from manuscript_guard.text.latex.words import _LETTERS, _MARKS

#: LaTeX's commands that print what their last argument in braces holds, and nothing else, those
#: that mark the words of a revision among them. Not a superscript: 10^3 is not 103. Nor a line
#: through words, which takes them back.
_PRINTS_IT = frozenset({
    "emph", "textbf", "textit", "textsc", "textsf", "textrm", "textup", "textmd", "textsl",
    "textnormal", "underline", "mbox", "fbox", "text", "textcolor", "colorbox", "hl", "ul",
    "uline", "uuline", "uwave", "dashuline", "dotuline",
})  # fmt: skip
#: Those that leave a formula's symbols as they are. A bold letter is another, and so is an
#: underlined one.
_COLOURS = frozenset({"textcolor", "color", "uline", "uwave", "protect", "leavevmode"})
#: Those that print nothing: a font, a size, a colour, and what joins or parts lines.
_PRINTS_NOTHING = frozenset({
    "color", "xspace", "protect", "relax", "leavevmode", "ignorespaces", "unskip", "noindent",
    "bf", "it", "sc", "rm", "sf", "tt", "sl", "em", "bfseries", "itshape", "scshape", "rmfamily",
    "sffamily", "ttfamily", "slshape", "upshape", "mdseries", "normalfont", "selectfont", "tiny",
    "scriptsize", "footnotesize", "small", "normalsize", "large", "Large", "LARGE", "huge",
    "Huge", "centering", "nolinebreak", "allowbreak", "boldmath", "unboldmath",
})  # fmt: skip
#: An accent, and a letter typed as a command, which the reader prints (`words.accented`).
ACCENTS = frozenset(name for name in (*_MARKS, *_LETTERS) if name.isalpha())
_READ = _PRINTS_IT | _PRINTS_NOTHING | ACCENTS | SPACES | set(SYMBOLS)
#: The signs a backslash stands before that the reader prints as LaTeX does, or as a space.
_SIGNS = frozenset("%$&#_{},;:!> -/()`'^\"~=.\n")

#: `\let\x\y`, and amsmath's operator, which `_DEFINES` leaves to others.
_LETS = re.compile(r"\\let[ \t]*\\([A-Za-z@]+)[ \t]*=?[ \t]*(\\(?:[A-Za-z@]+|.)|[^\s\\])")
_OPERATOR = re.compile(r"\\DeclareMathOperator\*?\s*(?:\{\s*)?\\([A-Za-z@]+)\s*\}?\s*(?=\{)")
_NAME = re.compile(r"\\?([A-Za-z@]+)")
_CONTROL_WORD = re.compile(r"\\([A-Za-z@]+)")
_PLAIN_TEXT = re.compile(r"(?:\s*#[1-9])*\s*")
#: An argument in a body, and what a backslash stands before, which is none: `\\#1` prints #1.
_PARAMETER = re.compile(r"(?s)\\.|#([1-9])")
_ENDS_ON_A_NAME = re.compile(r"\\[A-Za-z@]+\Z")
#: What TeX passes over after a command's name: spaces, and one line break.
_AFTER_NAME = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?")

#: `#1` to `#9` while a body is read, each a character no paper types.
_HELD = 0xE010
#: How far definitions are followed into one another, and how long what they make may be.
_STEPS, _LONG = 60, 20_000


@dataclass(frozen=True)
class Definition:
    """One definition, as it stands in a file: the command, what stands between its name and its
    body, its body, without remarks, how many arguments in braces it takes, None where it takes
    any other, and its place: its line, and its first character, which says which came last."""

    name: str
    head: str
    body: str
    takes: int | None
    path: Path
    line: int
    at: int

    @property
    def typed(self) -> str:
        """Its arguments and its body. Arguments in braces alone are given by their number,
        whichever way it is defined: `[2]{...}` is `#1#2{...}` and `{m m}{...}`."""
        head = self.head if self.takes is None else f"[{self.takes}]" if self.takes else ""
        return f"{head}{{{self.body}}}" if head else self.body


def defined(files: Sequence[tuple[Path, Source]]) -> Commands:
    """The commands the files define, in the order they stand."""
    found: dict[str, list[Definition]] = {}
    for path, source in files:
        for one in sorted(_definitions(path, source), key=lambda one: one.at):
            found.setdefault(one.name, []).append(one)
    return Commands({name: tuple(each) for name, each in found.items()})


def _definitions(path: Path, source: Source) -> Iterator[Definition]:
    text = _unread(source)

    def made(name: str, head: tuple[int, int], opened: int, end: int, takes: int | None,
             at: int) -> Definition:  # fmt: skip
        body = source.text[opened + 1 : end - 1] if text[opened : opened + 1] == "{" else (
            source.text[opened:end])  # fmt: skip
        return Definition(name, _one_line(source.text[head[0] : head[1]]), _one_line(body), takes,
                          path, source.text.count("\n", 0, at) + 1, at)  # fmt: skip

    for found in _LETS.finditer(text):
        yield made(found[1], (0, 0), found.start(2), found.end(), None, found.start())
    for found in _OPERATOR.finditer(text):
        opened = found.end()
        yield made(found[1], (0, 0), opened, _closing(text, opened), 0, found.start())
    at = 0
    while (found := _DEFINES.search(text, at)) is not None:
        at = found.end()
        if _LET.search(text, max(found.start() - 80, 0), found.start()):
            continue
        if "nvironment" in found[0]:
            at = _past_an_environment(text, at)
            continue
        name, after = _named(text, at)
        # `\expandafter\def\csname x\endcsname` names none that is used by its name.
        takes, opened = _form(text, found, after) if name not in ("", "csname") else (None, -1)
        if opened >= 0:
            at = _closing(text, opened)
            yield made(name, (after, opened), opened, at, takes, found.start())


def _named(text: str, at: int) -> tuple[str, int]:
    """The name a definition gives, braced or not, and where it ends; "" for none."""
    at = _SPACE.match(text, at).end()
    if text.startswith("{", at):
        end = _closing(text, at)
        found = _NAME.fullmatch(text[at + 1 : end - 1].strip())
    else:
        found = _CONTROL_WORD.match(text, at)
        end = found.end() if found else at
    return (found[1] if found else ""), end


def _past_an_environment(text: str, at: int) -> int:
    """Past the name, the options and the bodies of an environment's definition."""
    at = _SPACE.match(text, at).end()
    while text.startswith(("{", "["), at):
        closed = _closing(text, at) if text[at] == "{" else _closing(text, at, "[", "]")
        at = _SPACE.match(text, closed).end()
    return at


def _form(text: str, found: re.Match[str], after: int) -> tuple[int | None, int]:
    """How many arguments in braces the definition takes, None for any other kind, and where the
    body opens, -1 where there is none."""
    if found["tex"] or re.match(r"\\cs[gex]?def", found[0]):
        opened = _next_brace(text, after)
        given = text[after:opened]
        numbers = [int(one) for one in _PARAMETER.findall(given) if one]
        plain = _PLAIN_TEXT.fullmatch(given) and numbers == list(range(1, len(numbers) + 1))
        return (len(numbers) if plain else None), opened
    at = _SPACE.match(text, after).end()
    if found["one"]:
        given = []
        while text.startswith("[", at):
            end = _closing(text, at, "[", "]")
            given.append(text[at + 1 : end - 1].strip())
            at = _SPACE.match(text, end).end()
        count = 0 if not given else int(given[0]) if given[0].isdigit() else None
        return (count if len(given) < 2 else None), at if text.startswith("{", at) else -1
    if not text.startswith("{", at):
        return None, -1
    end = _closing(text, at)
    asked = "".join(text[at + 1 : end - 1].split())
    opened = _SPACE.match(text, end).end()
    takes = len(asked.replace("+", "")) if re.fullmatch(r"(?:\+?m)*", asked) else None
    return takes, opened if text.startswith("{", opened) else -1


def _unread(source: Source) -> str:
    """The file's text, its remarks and what TeX reads past as spaces, each offset kept."""
    out = list(source.text)
    for start, end in (*source.reading.comments, *source.reading.unprinted):
        for index in range(start, min(end, len(out))):
            if out[index] not in "\r\n":
                out[index] = " "
    return "".join(out)


def _one_line(text: str) -> str:
    """What is typed, without its remarks, on one line. A remark takes its line's end with it, and
    the spaces the next line opens on."""
    return " ".join(re.sub(_DEFINITION_COMMENT.pattern + r"[ \t]*", "", text).split())


class Commands:
    """The commands a paper defines, by name."""

    def __init__(self, definitions: dict[str, tuple[Definition, ...]] | None = None) -> None:
        self.definitions = definitions or {}
        self._printed: dict[str, str | None] = {}

    def __contains__(self, name: str) -> bool:
        return name in self.definitions

    def __iter__(self) -> Iterator[str]:
        return iter(self.definitions)

    def __bool__(self) -> bool:
        return bool(self.definitions)

    def prints(self, name: str) -> str | None:
        """What the command prints, each argument as `#1`; None where that is not known exactly."""
        held = self._held(name)
        return None if held is None else _shown(held)

    def typed(self, name: str) -> tuple[str, ...]:
        """Each definition of the command as it is typed, past its name, in order. One that comes
        back after another counts again: it is then the one in force."""
        every = [one.typed for one in self.definitions.get(name, ())]
        return tuple(one for at, one in enumerate(every) if not at or one != every[at - 1])

    def bodies(self, name: str) -> tuple[str, ...]:
        """Each body it is given, as typed, in order, each once."""
        return tuple(dict.fromkeys(one.body for one in self.definitions.get(name, ())))

    def within(self, name: str) -> tuple[str, ...]:
        """The paper's own commands its definitions use, in order."""
        return tuple(dict.fromkeys(
            used for one in self.definitions.get(name, ())
            for used in re.findall(r"\\([A-Za-z@]+)", one.body) if used in self and used != name
        ))  # fmt: skip

    def adds_nothing(self, name: str) -> bool:
        """Whether the command prints its arguments, each once and in order, and no more: a
        colour round the words of a revision. What the reader prints of it is then all of it."""
        held = self._held(name)
        if held is None:
            return False
        takes = self.definitions[name][-1].takes or 0
        return "".join(held.split()) == "".join(_holder(at + 1) for at in range(takes))

    def colours(self, name: str) -> int | None:
        """How many arguments a command takes, none or one, that prints no more than that and
        gives it a colour, or the line of a revision, which changes no symbol of a formula; None
        for any other."""
        takes = self.definitions[name][-1].takes if name in self else None
        if takes not in (0, 1) or not self.adds_nothing(name):
            return None
        whole = self.expanded(f"\\{name}" + "{}" * takes) or ""
        return takes if _COLOURS.issuperset(_CONTROL_WORD.findall(whole)) else None

    def joins(self, name: str, at: int) -> bool:
        """Whether the command prints its argument `at` and the next with nothing between."""
        held = self._held(name)
        return held is not None and _holder(at) + _holder(at + 1) in held

    def _held(self, name: str) -> str | None:
        if name not in self._printed:
            self._printed[name] = None  # one that comes back to itself is not read
            self._printed[name] = self._worked_out(name)
        return self._printed[name]

    def _worked_out(self, name: str) -> str | None:
        found = {(one.takes, one.body) for one in self.definitions.get(name, ())}
        if len(found) != 1:
            return None
        ((takes, _body),) = found
        if takes is None:
            return None
        whole = self.expanded("\\" + name + "".join(f"{{{_holder(at + 1)}}}"
                                                    for at in range(takes)))  # fmt: skip
        return None if whole is None else _read_out(whole)

    def expanded(self, text: str) -> str | None:
        """`text` with each command of the paper's own replaced by its body, as TeX does, until
        none is left; None where one of them takes what is not in braces, or is defined in two
        ways, or comes back to itself."""
        at = steps = 0
        while (used := _CONTROL.search(text, at)) is not None:
            name = used[0][1:]
            if name not in self:
                at = used.end()
                continue
            bodies = {(one.takes, one.body) for one in self.definitions[name]}
            steps += 1
            if len(bodies) != 1 or steps > _STEPS or len(text) > _LONG:
                return None
            ((takes, body),) = bodies
            given, end = _arguments(text, used.end(), takes)
            if given is None:
                return None
            held = {str(number): one for number, one in enumerate(given, 1)}
            body = _PARAMETER.sub(lambda one, held=held: held.get(one[1], "") if one[1] else one[0],
                                  body)  # fmt: skip
            # A name the body ends on is not run into the letter that follows.
            body += "{}" if _ENDS_ON_A_NAME.search(body) else ""
            text, at = text[: used.start()] + body + text[end:], used.start()
        return text


def _arguments(text: str, at: int, takes: int | None) -> tuple[list[str] | None, int]:
    """What the braces after a command's name hold, as many as it takes, and where they end; None
    where one is not there."""
    if takes is None:
        return None, at
    given = []
    for _one in range(takes):
        opened = _SPACE.match(text, at).end()
        if not text.startswith("{", opened):
            return None, at
        at = _closing(text, opened)
        given.append(text[opened + 1 : at - 1])
    return given, at if takes else _AFTER_NAME.match(text, at).end()


def _holder(at: int) -> str:
    return chr(_HELD + at)


def _shown(held: str) -> str:
    return re.sub(f"[{_holder(1)}-{_holder(9)}]", lambda one: f"#{ord(one[0]) - _HELD}", held)


def _read_out(text: str) -> str | None:
    """What LaTeX with no command of the paper's own in it prints, or None where it holds what is
    not read exactly here."""
    from manuscript_guard.text.latex.printed import printed

    if not text.strip():
        return ""
    reading = read(text, body=True)
    if (reading.refusals or reading.skipped or reading.inputs or reading.cited
            or any(display for _start, _end, display in reading.maths)):  # fmt: skip
        return None
    for used in _CONTROL.finditer(text):
        if any(start <= used.start() < end - 1 for start, end, _display in reading.maths):
            continue  # inline maths is given as it is typed
        name = used[0][1:]
        if name not in _READ and name not in _SIGNS:
            return None
    return " ".join(printed([Source("", text, reading)], quoting=True).text.split())


__all__ = ["ACCENTS", "Commands", "Definition", "defined"]
