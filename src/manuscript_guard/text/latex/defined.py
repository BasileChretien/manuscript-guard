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

import posixpath
import re
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path

from manuscript_guard.text.latex.commands import SPACES, SYMBOLS
from manuscript_guard.text.latex.mask import _DEFINITION_COMMENT, NUL, Reading, read
from manuscript_guard.text.latex.structure import (
    _CONTROL,
    _DEFINES,
    _LET,
    _SPACE,
    Source,
    _closing,
    _next_brace,
)
from manuscript_guard.text.latex.words import _FOLDING, _LETTERS, _MARKS, folded, letters

#: LaTeX's commands that set what their argument holds in a font of its own, or in a box, and
#: those that change the font of what follows. Words in it are the same words. A letter of a
#: formula is another symbol: a bold x is a vector.
_SETS_IT = frozenset({
    "emph", "textbf", "textit", "textsc", "textsf", "textrm", "textup", "textmd", "textsl",
    "textnormal", "underline", "mbox", "fbox", "text",
})  # fmt: skip
_SETS_WHAT_FOLLOWS = frozenset({
    "bf", "it", "sc", "rm", "sf", "tt", "sl", "em", "bfseries", "itshape", "scshape", "rmfamily",
    "sffamily", "ttfamily", "slshape", "upshape", "mdseries", "normalfont", "boldmath",
    "unboldmath",
})  # fmt: skip
#: Those that print what their last argument in braces holds, and nothing else, those that mark
#: the words of a revision among them. Not a superscript: 10^3 is not 103. Nor a line through
#: words, which takes them back.
_PRINTS_IT = _SETS_IT | {
    "textcolor", "colorbox", "hl", "ul", "uline", "uuline", "uwave", "dashuline", "dotuline",
}  # fmt: skip
#: Those that leave a formula's symbols as they are. A bold letter is another, and so is an
#: underlined one.
_COLOURS = frozenset({"textcolor", "color", "uline", "uwave", "protect", "leavevmode"})
#: Those that print nothing: a font, a size, a colour, and what joins or parts lines.
_PRINTS_NOTHING = _SETS_WHAT_FOLLOWS | {
    "color", "xspace", "protect", "relax", "leavevmode", "ignorespaces", "unskip", "noindent",
    "selectfont", "tiny", "scriptsize", "footnotesize", "small", "normalsize", "large", "Large",
    "LARGE", "huge", "Huge", "centering", "nolinebreak", "allowbreak",
}  # fmt: skip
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
#: A command's name and the spaces after it, which end the name and do not print.
_SPACED_NAME = re.compile(r"\\([A-Za-z@]+)[ \t\r\n]+(.?)", re.DOTALL)
#: A colour set for what follows, which passes over the spaces after it.
_COLOUR = re.compile(r"(\\color(?:\[[^][]*\])?\{[^{}]*\})[ \t\r\n]+")
_PLAIN_TEXT = re.compile(r"(?:\s*#[1-9])*\s*")
#: An argument in a body, and what a backslash stands before, which is none: `\\#1` prints #1.
_PARAMETER = re.compile(r"(?s)\\.|#([1-9])")
_ENDS_ON_A_NAME = re.compile(r"\\[A-Za-z@]+\Z")
#: A body that ends on xspace's command, which puts a space after it or none, and one where it
#: stands anywhere else. `{}` is what keeps a name from the letter that follows (`expanded`);
#: typed there, it is what xspace puts no space before, so while a text is expanded the first is
#: `_ENDED`, a character no paper types.
_ENDS_ON_XSPACE = re.compile(r"\\xspace\s*(?:\{\})?\s*\Z")
_XSPACE_CLOSED = re.compile(r"\\xspace\s*\{\s*\}\s*\Z")
_XSPACE = re.compile(r"\\xspace(?![A-Za-z@])")
_ENDED = chr(0xE01A)
#: What the xspace package puts no space before: a sign, a brace, a space, and a footnote's mark.
_NO_SPACE_BEFORE = re.compile(
    r"[,.'/?;:!~)\-{}\s]|\\(?:[ /]|(?:bgroup|egroup|space|footnote|footnotemark)(?![A-Za-z@]))"
)
#: What TeX passes over after a command's name: spaces, and one line break.
_AFTER_NAME = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?")

#: `#1` to `#9` while a body is read, each a character no paper types, and, as `#0`, what stands
#: round a body, so that a space at its edge is kept.
_HELD = 0xE010
#: How far definitions are followed into one another, and how long what they make may be.
_STEPS, _LONG = 60, 20_000


@dataclass(frozen=True)
class Definition:
    """One definition, as it stands in a file: the command, what stands between its name and its
    body, its body, without remarks, how many arguments in braces it takes, None where it takes
    any other, and its place: its line, and its first character; whether it defines only what
    nothing has defined before it, a `\\providecommand`; and whether its body begins and ends on
    a space, which prints."""

    name: str
    head: str
    body: str
    takes: int | None
    path: Path
    line: int
    at: int
    provides: bool = False
    edges: tuple[bool, bool] = (False, False)

    @property
    def whole(self) -> str:
        """Its body with the spaces at its edges."""
        return " " * self.edges[0] + self.body + " " * self.edges[1]

    @property
    def typed(self) -> str:
        """Its arguments and its body. Arguments in braces alone are given by their number,
        whichever way it is defined: `[2]{...}` is `#1#2{...}` and `{m m}{...}`."""
        head = self.head if self.takes is None else f"[{self.takes}]" if self.takes else ""
        return f"{head}{{{self.body}}}" if head else self.body


def defined(files: Sequence[tuple[Path, Source]]) -> Commands:
    """The commands the files define, in the order LaTeX reads them, the entry file the first."""
    found: dict[str, list[Definition]] = {}
    for one in _as_read(files):
        each = found.setdefault(one.name, [])
        # One that only provides is passed over after another, and so never the one in force.
        each.insert(0 if one.provides else len(each), one)
    return Commands({name: tuple(each) for name, each in found.items()})


def _as_read(files: Sequence[tuple[Path, Source]]) -> Iterator[Definition]:
    """Each definition where LaTeX comes to it: a file that another inputs, and a package of the
    author's that it loads, is read where its name stands, and not after the whole of the other."""
    left = {source.path: (path, source) for path, source in files}
    beside = posixpath.dirname(files[0][1].path) if files else ""

    def read_in(name: str) -> Iterator[Definition]:
        path, source = left.pop(name)
        loads = [(at, posixpath.join(beside, f"{package}.sty"))
                 for at, package in source.reading.packages]  # fmt: skip
        found = [(one.at, one) for one in _definitions(path, source)]
        for _at, one in sorted([*found, *loads, *source.targets], key=lambda each: each[0]):
            if isinstance(one, Definition):
                yield one
            elif one in left:
                yield from read_in(one)

    while left:  # the entry file first, and then any that nothing here says the place of
        yield from read_in(next(iter(left)))


def _definitions(path: Path, source: Source) -> Iterator[Definition]:
    text = unread(source)

    def made(name: str, head: tuple[int, int], opened: int, end: int, takes: int | None,
             at: int, provides: bool = False) -> Definition:  # fmt: skip
        body = source.text[opened + 1 : end - 1] if text[opened : opened + 1] == "{" else (
            source.text[opened:end])  # fmt: skip
        bare = _no_remarks(body)
        edges = bare[:1].isspace(), bare[-1:].isspace() and bool(bare.strip())
        return Definition(name, _one_line(source.text[head[0] : head[1]]), _one_line(body), takes,
                          path, source.text.count("\n", 0, at) + 1, at, provides,
                          edges)  # fmt: skip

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
            yield made(name, (after, opened), opened, at, takes, found.start(),
                       found[0].lower().startswith("\\provide"))  # fmt: skip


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


def unread(source: Source) -> str:
    """The file's text, its remarks and what TeX reads past as spaces, each offset kept."""
    out = list(source.text)
    for start, end in (*source.reading.comments, *source.reading.unprinted):
        for index in range(start, min(end, len(out))):
            if out[index] not in "\r\n":
                out[index] = " "
    return "".join(out)


def _one_line(text: str) -> str:
    """What is typed, without its remarks, on one line."""
    return " ".join(_no_remarks(text).split())


def _no_remarks(text: str) -> str:
    """What is typed without its remarks. Each takes its line's end with it, and the spaces the
    next line opens on."""
    return re.sub(_DEFINITION_COMMENT.pattern + r"[ \t]*", "", text)


class Commands:
    """The commands a paper defines, by name."""

    def __init__(self, definitions: dict[str, tuple[Definition, ...]] | None = None) -> None:
        self.definitions = definitions or {}
        self._printed: dict[str, str | None] = {}
        self._whole: dict[tuple[str, bool], str | None] = {}
        self._pieces: dict[tuple[str, bool], tuple[str, ...] | None] = {}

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

    def symbols(self, name: str) -> str | None:
        """What the command gives in a formula, each argument as `#1`: what it prints, or, where it
        sets a letter in another font or what it prints is not known, its body with each command of
        the paper's own in it replaced by its own. None where one of those is not known exactly."""
        whole, prints = self._replaced(name), self.prints(name)
        if whole is None:
            return None
        sets = _SETS_IT | _SETS_WHAT_FOLLOWS
        if prints is not None and sets.isdisjoint(_CONTROL_WORD.findall(whole)):
            return prints
        return _shown(whole)

    def pieces(self, name: str, *, cell: bool = False) -> tuple[str, ...] | None:
        """What the command prints before its first argument, between each two and after the last,
        the spaces at the edges kept: one text for a command that takes none. None where that is
        not known exactly, and where an argument does not print once and in order. With `cell`, as
        the reader gives the same words typed in a table's cell."""
        if (name, cell) not in self._pieces:
            known = not cell or self.pieces(name) is not None
            self._pieces[name, cell] = self._in_pieces(name, cell) if known else None
        return self._pieces[name, cell]

    def in_print(self, text: str) -> str | None:
        """What a text of the paper prints, with what each command of its own in it does. None
        where that is not known exactly."""
        whole = self.expanded(_no_remarks(text), edges=True, xspace=True)
        return None if whole is None else _read_out(whole)

    def _in_pieces(self, name: str, cell: bool) -> tuple[str, ...] | None:
        whole = self._replaced(name, edges=True)
        if whole is None or len(_XSPACE.findall(whole)) > self.spaces(name):
            return None
        edge = _holder(0)
        held = (_in_a_cell if cell else _read_out)(edge + whole + edge)
        if held is None or held[:1] != edge or held[-1:] != edge:
            return None
        each = re.split(f"([{_holder(1)}-{_holder(9)}])", held[1:-1])
        takes = self.definitions[name][-1].takes or 0
        in_order = [_holder(at + 1) for at in range(takes)]
        return tuple(each[::2]) if each[1::2] == in_order else None

    def spaces(self, name: str) -> bool:
        """Whether what the command prints ends on the xspace package's command, which puts a
        space after it where a word follows."""
        closed = any(_XSPACE_CLOSED.search(one.body) for one in self.definitions.get(name, ()))
        return not closed and bool(_ENDS_ON_XSPACE.search(self._replaced(name) or ""))

    def spaced_from(self, text: str, at: int) -> bool | None:
        """Whether xspace puts a space before what stands at `at`. The package reads a command of
        the paper's own there as what it prints, which may start on an argument: None where what
        it starts on is not known."""
        while (own := _CONTROL_WORD.match(text, at)) is not None and own[1] in self:
            whole = self._replaced(own[1], edges=True)
            if not whole:
                return None
            if not _holder(1) <= whole[0] <= _holder(9):
                text, at = whole, 0
                break
            given, _after = self.given(own[1], text, own.end())
            opened, closed = given[ord(whole[0]) - _HELD - 1] if given else (0, 0)
            if not text[opened + 1 : closed - 1].strip():
                return None
            at = opened + 1
        return at < len(text) and not _NO_SPACE_BEFORE.match(text, at)

    def given(self, name: str, text: str, at: int) -> tuple[list[tuple[int, int]] | None, int]:
        """Where each argument of a use of the command stands in `text`, a file's without its
        remarks, past the name that ends at `at`: each from its brace to past the one that closes
        it, None where one is not in braces. And where what follows the use starts: past the
        spaces after the name, where the command takes none."""
        takes = self.definitions[name][-1].takes or 0
        found = []
        for _one in range(takes):
            opened = _SPACE.match(text, at).end()
            if not text.startswith("{", opened):
                return None, at
            at = _closing(text, opened)
            found.append((opened, at))
        return found, at if takes else _AFTER_NAME.match(text, at).end()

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
        whole = self._replaced(name)
        return None if whole is None else _read_out(whole)

    def _replaced(self, name: str, *, edges: bool = False) -> str | None:
        """The body of a command with no other of the paper's own in it, its arguments held, and
        with `edges` the spaces at the edges of each body, which print."""
        if (name, edges) not in self._whole:
            found = {(one.takes, one.whole if edges else one.body)
                     for one in self.definitions.get(name, ())}  # fmt: skip
            takes = next(iter(found))[0] if len(found) == 1 else None
            self._whole[name, edges] = None if takes is None else self.expanded(
                "\\" + name + "".join(f"{{{_holder(at + 1)}}}" for at in range(takes)),
                edges=edges)  # fmt: skip
        return self._whole[name, edges]

    def expanded(self, text: str, *, edges: bool = False, xspace: bool = False) -> str | None:
        """`text` with each command of the paper's own replaced by its body, as TeX does, until
        none is left, and with `xspace` that package's command by the space it puts there or none;
        None where one of them takes what is not in braces, or is defined in two ways, or comes
        back to itself, and where that space is not known."""
        at = steps = 0
        while (used := _CONTROL.search(text, at)) is not None:
            name = used[0][1:]
            if xspace and name == "xspace" and name not in self:
                end = _AFTER_NAME.match(text, used.end()).end()
                while text.startswith(_ENDED, end):
                    end += 1
                if (adds := self.spaced_from(text, end)) is None:
                    return None
                text, at = f"{text[: used.start()]}{_ENDED}{' ' * adds}{text[end:]}", used.start()
                continue
            if name not in self:
                at = used.end()
                continue
            bodies = {(one.takes, one.whole if edges else one.body)
                      for one in self.definitions[name]}  # fmt: skip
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
            body += _ENDED if _ENDS_ON_A_NAME.search(body) else ""
            text, at = text[: used.start()] + body + text[end:], used.start()
        return re.sub(f"{_ENDED}+", "{}", text)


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
    if (closed := _closed_up(text, reading)) != text:
        text, reading = closed, read(closed, body=True)
    accents = {found.start(): folded(found) for found in _FOLDING.finditer(text)}
    for used in _CONTROL.finditer(text):
        if any(start <= used.start() < end - 1 for start, end, _display in reading.maths):
            continue  # inline maths is given as it is typed
        name = used[0][1:]
        if name not in _READ and name not in _SIGNS or (
                name in _MARKS and accents.get(used.start()) is None):  # one over no letter
            return None
    # A letter typed as a command is written as it prints: a text's reader takes it for one beside
    # another letter alone.
    if (spelt := letters(text)) != text:
        text, reading = spelt, read(spelt, body=True)
    return " ".join(printed([Source("", text, reading)], quoting=True).text.split())


def _in_a_cell(text: str) -> str:
    """What `_read_out` reads, as the reader gives a cell: two hyphens as they are typed, and a
    letter without the accent typed over it."""
    from manuscript_guard.text.latex.views import markdown_view

    text = _closed_up(text, read(text, body=True))
    view = markdown_view(Source("", text, read(text, body=True)), [], blank=NUL)
    return " ".join(view.replace(NUL, "").split())


def _closed_up(text: str, reading: Reading) -> str:
    """`text` without the spaces that only end a command's name, or follow a colour's, which the
    reader prints: in "({\\bf 412})" none stands before the number. Those of a formula and of an
    accent's letter, `\\c c`, are left."""
    def typed(found: re.Match[str]) -> bool:
        return found[1] in _MARKS or any(start <= found.start() < end
                                         for start, end, _display in reading.maths)  # fmt: skip

    def closed(found: re.Match[str]) -> str:
        ends = "{}" if found[2].isalpha() else ""
        return found[0] if typed(found) else f"\\{found[1]}{ends}{found[2]}"

    if not reading.maths:
        text = _COLOUR.sub(r"\1", text)
    return _SPACED_NAME.sub(closed, text)


__all__ = ["ACCENTS", "Commands", "Definition", "defined", "unread"]
