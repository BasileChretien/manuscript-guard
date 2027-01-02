"""What the reader leaves out of a LaTeX version, and where: the commands the paper defines for
itself, and its displayed formulas.

The reader prints neither (`text.latex.mask`), so a section whose one number changed in
`\\newcommand{\\total}{412}`, or in an `equation`, was said to be the same in both versions. What
a plain command prints is put into the text that is compared and quoted from (`comparing.plain`),
and that text stays without the others. Beside it each section, each table and each caption is
kept as it reads with a mark where one of them stands (`marked`), and nothing is said to be the
same unless what stands there prints the same too (`Both.unlike`).

A command counts only where it would print: one that sizes a picture or names a label changes no
word. One that prints its arguments and no more, a colour round the words of a revision, counts
nowhere (`Commands.adds_nothing`). One the paper's files do not define, a package's, is not seen
here (DESIGN.md, Known gaps).

Two arguments side by side are parted by a space, and so are two words that only such a command
stands between: "1.42\\ci{1.10}{1.83}" read "1.421.101.83".
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from manuscript_guard.comparing.plain import plain_uses
from manuscript_guard.said import ored, say
from manuscript_guard.text.latex.defined import ACCENTS, Commands, unread
from manuscript_guard.text.latex.mask import NUL

if TYPE_CHECKING:
    from manuscript_guard.comparing.plain import Plain
    from manuscript_guard.comparing.versions import Display
    from manuscript_guard.text.latex.structure import Source

#: Round the name of a command, and round a displayed formula as it is typed, in a marked text;
#: and round the name of a plain command and what it prints at one place (`comparing.plain`):
#: where it stands, right after its name, and after each of its arguments.
_COMMAND, _FORMULA, _PRINTS = chr(0xE0F0), chr(0xE0F1), chr(0xE0F3)
_MARKS = re.compile(f"{_COMMAND}([^{_COMMAND}]*){_COMMAND}|{_FORMULA}([^{_FORMULA}]*){_FORMULA}"
                    f"|{_PRINTS}([^{_PRINTS}]*){_PRINTS}([^{_PRINTS}]*){_PRINTS}")  # fmt: skip
#: A mark while the text is read, one character as the reader's view keeps every place: the
#: private planes', which no paper types.
_FIRST, _LAST = 0xF0000, 0x10FFFD
_HELD = re.compile(f"[{chr(_FIRST)}-{chr(_LAST)}]")
#: What a mark opens on. An escape is one too, with no name.
_OPENS = (_COMMAND, _FORMULA, _PRINTS)
#: A command typed in a formula, which a text with its inline maths as typed holds, or what else
#: a backslash stands before, with no name: `\\\\`, which ends a line.
_TYPED = re.compile(r"\\(?:([A-Za-z@]+)|.)")
#: What opens and closes a displayed formula, and what prints nothing in it.
_FRAME = re.compile(
    r"\A(?:\$\$|\\\[|\\begin\s*\{[^{}]*\})|(?:\$\$|\\\]|\\end\s*\{[^{}]*\})\Z"
    r"|\\(?:label|nonumber|notag)(?![A-Za-z@])(?:\s*\{[^{}]*\})?|(?<!\\)%[^\n]*\n?"
)
#: In a formula on one line, what keeps its spaces: words that are set as words, a command's name
#: before a letter, and `\\ `; then any other space, which prints nothing.
_SETS_WORDS = r"\\(?:text[a-z]*|[mhf]box|intertext|shortintertext|tag\*?|verb)(?![A-Za-z@])"
_IDLE = re.compile(rf"({_SETS_WORDS}\s*\{{[^{{}}]*\}}|\\[A-Za-z@]+ (?=[A-Za-z@])|\\.)| ")
#: What the braces after hold an argument of, and do not only group.
_TAKES_AN_ARGUMENT = re.compile(r"(?:\\[A-Za-z@]*\*?|[\]}^_])\s*\Z")
#: What a power or an index is of, its braces there or not: a symbol, or a number.
_ONE_SYMBOL = re.compile(r"\\[A-Za-z@]+|\\?.|\d[\d.,]*")
#: What prints nothing in a formula and changes no symbol in it; and a command with the empty
#: braces that only end its name.
_NO_SYMBOL = re.compile(
    r"\\(?:xspace|protect|relax|leavevmode|ignorespaces|unskip|noindent)(?![A-Za-z@])"
)
_ENDED = re.compile(r"(\\[A-Za-z@]+)\{\}")
#: A `*` the authors typed, while a text is compared with it and not without.
_STAR = chr(0xE0F2)
_GAP = re.compile(r"[ \t]*(?:\r?\n[ \t]*)?")
#: How many commands a note names, and how much of what each prints.
_NAMED, _LENGTH = 12, 60
#: And in a fact of its own.
_LONGER = 160


class Marks:
    """The marks of one version, each a character while its files are read (`held`), and then
    written out (`written`)."""

    def __init__(self) -> None:
        self._marks: dict[str, str] = {}

    def held(self, mark: str) -> str:
        at = min(_FIRST + len(self._marks), _LAST)
        return self._marks.setdefault(mark, chr(at))

    def written(self, text: str) -> str:
        each = {one: mark for mark, one in self._marks.items()}
        return _HELD.sub(lambda found: each.get(found[0], ""), text)


def parted(source: Source, commands: Commands) -> Source:
    """The source with a space between two arguments, and between two words that only a command of
    the paper's own stands between, where it prints more than its arguments. A plain command
    prints what stands between them, and its first is parted only from another command's last."""
    text, masked = unread(source), source.reading.masked
    out, ended = list(masked), set()
    plain = {one.start for one in plain_uses(source, commands)}
    for start, end, name in source.reading.commands:
        if name in ACCENTS and name not in commands:
            continue
        if start in plain:
            if start in ended and _joined(masked, start):
                out[start] = _blank(out[start])
            continue
        ended.update(closed for _opened, closed in _taken(text, end))
        for at in _between(text, end, commands, name):
            if masked[end:at].strip("\0 \r\n"):  # in a unit, which the view leaves out, none prints
                out[at] = _blank(out[at])
        if name in commands and not commands.adds_nothing(name) and _joined(masked, start):
            out[start] = _blank(out[start])
    return _with(source, out)


def marked(source: Source, commands: Commands, marks: Marks, *, cells: bool = False) -> Source:
    """`parted`, with a mark at each command the reader does not know, what a plain one prints in
    it, with `cells` as in a table's cell, and at each displayed formula. Every other place, and
    each line, stays where it was."""
    out = list(parted(source, commands).reading.masked)
    plain = {one.start: one for one in plain_uses(source, commands, cells=cells)}
    for start, _end, name in source.reading.commands:
        spaced = out[start] == " "  # the space `parted` put there
        if name not in ACCENTS or name in commands:
            out[start] = marks.held(of_command(name) + " " * spaced)
        if (use := plain.get(start)) is None:
            continue
        for at, mark in of_plain(use):
            out[at] = marks.held(" " * (at == start and spaced) + mark)
        for at in use.gone:
            out[at] = NUL
    maths = []
    for start, end, display in source.reading.maths:
        if display and end - start > 2:
            typed = " ".join(_FRAME.sub(" ", source.text[start:end].strip()).split())
            out[start] = marks.held(f"{_FORMULA}{typed}{_FORMULA}")
            # The view writes a formula in place of its whole span: the mark is left before it.
            start += 2
        maths.append((start, end, display))
    return _with(source, out, tuple(maths))


def of_command(name: str) -> str:
    return f"{_COMMAND}{name}{_COMMAND}"


def of_plain(use: Plain) -> Iterator[tuple[int, str]]:
    """What is written for a plain command in a marked text, by the place it goes to: its name,
    where it prints nothing before its first argument too, and what it prints."""
    for at, text in {use.start: "", **dict(use.texts)}.items():
        mark = f"{_PRINTS}{use.name}{_PRINTS}{text}{_PRINTS}"
        yield at, (of_command(use.name) if at == use.start else "") + mark


def _with(source: Source, out: list[str], maths: tuple | None = None) -> Source:
    reading = replace(source.reading, masked="".join(out),
                      maths=source.reading.maths if maths is None else maths)  # fmt: skip
    return replace(source, reading=reading)


def _joined(masked: str, at: int) -> bool:
    """Whether what the reader leaves out at `at` has a word right before it and right after."""
    before, after = at - 1, at
    while before >= 0 and masked[before] == "\0":
        before -= 1
    while after < len(masked) and masked[after] == "\0":
        after += 1
    return before >= 0 and after < len(masked) and masked[before].isalnum() and (
        masked[after].isalnum())  # fmt: skip


def _blank(char: str) -> str:
    """A space in the place of what the reader leaves out, and nothing else changed."""
    return " " if char == "\0" else char


def _between(text: str, at: int, commands: Commands, name: str) -> Iterator[int]:
    """Where the arguments after a command stand side by side: the brace that opens each but the
    first. Not where the command itself prints the two with nothing between."""
    for taken, (opened, _closed) in enumerate(_taken(text, at)):
        if taken and not commands.joins(name, taken):
            yield opened


def _taken(text: str, at: int) -> Iterator[tuple[int, int]]:
    """Each argument that stands after a command's name, in braces or brackets: where it opens,
    and past where it closes."""
    from manuscript_guard.text.latex.structure import _closing

    at += text.startswith("*", at)
    while True:
        opened = _GAP.match(text, at).end()
        if text.startswith("{", opened):
            at = _closing(text, opened)
        elif text.startswith("[", opened):
            at = _closing(text, opened, "[", "]")
        else:
            return
        yield opened, at


# --------------------------------------------------------------------------- a marked text


def written_out(text: str, marks: Marks) -> str:
    """The marks of a text `printed` gave, written out. A line that opens on one is escaped here
    where Markdown would read it as a heading or a rule, as `printed` escapes any other."""
    from manuscript_guard.text.latex.printed import _MARKDOWN_LINE

    lines = marks.written(text).split("\n")
    for at, line in enumerate(lines):
        if line.lstrip()[:1] in _OPENS and _MARKDOWN_LINE.match(unmarked(line)):
            lines[at] = f"{_PRINTS}{_PRINTS}\\{_PRINTS}{line.lstrip()}"
    return "\n".join(lines)


def unmarked(text: str) -> str:
    """A marked text as it reads, with what its plain commands print."""
    return _MARKS.sub(lambda mark: mark[4] or "", text)


def _is_plain(mark: re.Match[str]) -> bool:
    """Whether a mark is the name of a plain command, whose words the text has."""
    return mark[1] is not None and mark.string.startswith(_PRINTS, mark.end())


def _says_words(name: str, commands: Commands) -> bool:
    """Whether a command prints a word or a number round its arguments, and not a sign alone."""
    return bool(re.search(r"\w", re.sub(r"#[1-9]", "", commands.prints(name) or "")))


def marks_in(text: str) -> str:
    """The marks of a text alone, without the words a plain command prints, which the text has."""
    return "".join(mark[0] if mark[4] is None else f"{_PRINTS}{mark[3]}{_PRINTS}{_PRINTS}"
                   for mark in _MARKS.finditer(text))  # fmt: skip


def named(text: str, commands: Commands) -> str:
    """A marked text with what each plain command prints, and the name of any other of the paper's
    own that prints more than its arguments, for who reads it: "We counted \\total adults"."""
    return _MARKS.sub(lambda mark: mark[4] or (
        f" \\{mark[1]} " if _counts(mark[1], commands) and not _is_plain(mark) else ""), text)


def _counts(name: str | None, commands: Commands) -> bool:
    return bool(name) and name in commands and not commands.adds_nothing(name)


def used(text: str) -> Iterator[str]:
    """Each command in a marked text, by its name, in order: marked, or typed in a formula."""
    for found in re.finditer(f"{_MARKS.pattern}|{_TYPED.pattern}", text):
        if found[1] is not None:
            yield found[1]
        elif found[2] is not None:
            yield from filter(None, _TYPED.findall(found[2]))
        elif found[5] is not None:
            yield found[5]


def used_in_formulas(text: str) -> Iterator[str]:
    """Those of `used` that stand in a formula, displayed or in a line."""
    text = _MARKS.sub(lambda mark: mark[2] or " ", text)
    yield from filter(None, _TYPED.findall(text))


def left_out(texts: Iterable[str], commands: Commands) -> tuple[str, ...]:
    """The commands of the paper's own whose words the texts leave out, in the order they stand."""
    return tuple(dict.fromkeys(mark[1] for text in texts for mark in _MARKS.finditer(text)
                               if _counts(mark[1], commands) and not _is_plain(mark)
                               and commands.prints(mark[1]) != ""))  # fmt: skip


def left_out_said(names: Sequence[str], commands: Commands, *, given: bool = False) -> str:
    """What is said of a version whose text leaves out one command or more; `given` where the
    text has their names in their places."""
    each = _first([_with_what_it_prints(name, commands) for name in names[:_NAMED]], len(names))
    if given:
        return say("its text leaves out what {count} commands of the authors' own print, and gives "
                   "their names: {commands}" if len(names) > 1 else
                   "its text leaves out what {count} command of the authors' own prints, and gives "
                   "its name: {commands}", count=len(names), commands=each)  # fmt: skip
    return say("its text leaves out what {count} commands of the authors' own print: {commands}"
               if len(names) > 1 else
               "its text leaves out what {count} command of the authors' own prints: {commands}",
               count=len(names), commands=each)  # fmt: skip


def _with_what_it_prints(name: str, commands: Commands) -> str:
    return say("{command} ({what})", command=f"\\{name}", what=_what(name, commands, _LENGTH))


def _what(name: str, commands: Commands, length: int) -> str:
    """What a command prints, or how it is defined where that is not known, quoted."""
    prints = commands.prints(name)
    return _each(commands.bodies(name) if prints is None else (prints,), length)


def _each(given: Sequence[str], length: int = _LONGER) -> str:
    return ored([_quoted(one, length) for one in given])


def _quoted(text: str, length: int) -> str:
    """A text between quotation marks, its backslashes as typed. Put together with `+`, so that
    a text cut still knows what it was (`findings.Cut`)."""
    from manuscript_guard.findings import cut

    if not text:
        return say("nothing")
    return "'" + (text if len(text) <= length else cut(text, length - 3) + "...") + "'"


def _first(parts: Sequence[str], of: int) -> str:
    """"a", "a and b", "a, b and c": the parts given, and how many more there are `of` them."""
    each = [*parts, *([say("{count} more", count=of - len(parts))] if of > len(parts) else [])]
    if len(each) < 2:
        return each[0] if each else ""
    return say("{parts} and {last}", parts=each[:-1], last=each[-1])


def _names_said(names: Sequence[str]) -> str:
    """Commands by their names, the first of them where they are many."""
    return _first([f"\\{name}" for name in names[:_NAMED]], len(names)) or say("none")


# ---------------------------------------------------------------------- two versions of one


@dataclass(frozen=True)
class Changed:
    """A command that does not stand for the same in both versions, said, and whether v2 defines
    it, which is then where it is shown."""

    name: str
    message: str
    in_new: bool


class Both:
    """The commands of two versions side by side. Those that print more than their arguments in
    either are `counted`."""

    def __init__(self, old: Commands, new: Commands) -> None:
        self.old, self.new = old, new
        self.counted = frozenset(name for name in (*old, *new)
                                 if _counts(name, old) or _counts(name, new))  # fmt: skip
        #: Those defined otherwise, and with them those that use one, straight or through another.
        self._redefined = frozenset(name for name in (*old, *new)
                                    if _is(name, old) != _is(name, new))  # fmt: skip
        #: Those that print the same words in another font, which is another symbol in a formula.
        self._restyled = frozenset(
            name for name in old if name in new and name not in self._redefined
            and self._in_a_formula(name, old) != self._in_a_formula(name, new))  # fmt: skip
        self._uses: dict[str, tuple[str, ...]] = {}
        self._otherwise = self._reached_from(self._redefined)
        self._otherwise_in_formulas = self._reached_from(self._redefined | self._restyled)

    def _within(self, name: str) -> tuple[str, ...]:
        """The paper's own commands that one uses, in the versions where what it prints is not
        known: what it prints holds what each of them does."""
        if name not in self._uses:
            self._uses[name] = tuple(dict.fromkeys(
                used for each in (self.new, self.old) if name in each and each.prints(name) is None
                for used in each.within(name)))  # fmt: skip
        return self._uses[name]

    def _reached_from(self, names: frozenset[str]) -> frozenset[str]:
        """The names, and each command that uses one of them, straight or through another."""
        users: dict[str, list[str]] = {}
        for name in dict.fromkeys((*self.old, *self.new)):
            for used in self._within(name):
                users.setdefault(used, []).append(name)
        found, left = set(names), list(names)
        while left:
            for user in users.get(left.pop(), ()):
                if user not in found:
                    found.add(user)
                    left.append(user)
        return frozenset(found)

    def written(self, text: str) -> str:
        """A marked text with each command counted by its name, where it stands."""
        return _MARKS.sub(lambda mark: f" \\{mark[1]} " if mark[1] in self.counted else (
            " " if mark[4] else ""), text)  # what parts two arguments

    def printed(self, text: str, commands: Commands, apart: Sequence[str] = (), *,
                stars: bool = False) -> str:  # fmt: skip
        """A marked text with what each command counted stands for in one version, so that two
        that print the same are the same whatever their names. Those `apart` stand by theirs.
        The text is as a quote is compared, without its `*`, or with them where `stars`; what a
        command prints is whole."""
        from manuscript_guard.gates.revision import as_quoted

        plain = Marks()

        def held(mark: re.Match[str]) -> str:
            if mark[3] is not None:
                if not mark[3]:
                    return mark[4]  # an escape, which is read as a typed one
                return " " if mark[3] in apart else plain.held(mark[4]) if mark[4] else ""
            left = mark[1] in self.counted and (mark[1] in apart or not _is_plain(mark))
            return f" {mark[0]} " if left else ""

        def written(mark: re.Match[str]) -> str:
            name = mark[1]
            return f"\\{name}" if name in apart else self._stands_for(name, commands)

        text = _MARKS.sub(held, text)
        quoted = as_quoted(text.replace("*", _STAR) if stars else text)
        whole = " ".join(plain.written(_MARKS.sub(written, quoted)).split())
        return re.sub(rf" ?[*{_STAR}] ?", "*", whole) if stars else whole

    def _stands_for(self, name: str, commands: Commands) -> str:
        """What a command prints in one version, or where that is not known each definition of it
        as typed; its name and its version where one that it uses is defined otherwise."""
        prints = commands.prints(name)
        if prints is not None:
            return prints
        if any(used in self._otherwise for used in self._within(name)):
            return f"\\{name} {'v1' if commands is self.old else 'v2'}"
        return "\n".join(commands.typed(name))

    def _in_a_formula(self, name: str, commands: Commands) -> str | None:
        """What a command gives in a formula in one version, None where that is not known."""
        symbols = commands.symbols(name)
        return None if symbols is None else _without_idle(_uncoloured(symbols, commands))

    def unlike(self, was: str, now: str) -> tuple[list[str], bool]:
        """Why two marked texts that read the same are not the same, none where they are, and
        whether a command is among the reasons: another command, one that stands for something
        else, or another displayed formula."""
        changed = self._changed_in(was, now)
        # A star typed in place of the command that prints one changes nothing, and neither does
        # one typed beside a command, which the two texts were compared without.
        same = any(self.printed(was, self.old, changed, stars=stars)
                   == self.printed(now, self.new, changed, stars=stars)
                   for stars in (False, True))  # fmt: skip
        reasons = self._why(was, now, changed, same)
        of_a_command = bool(reasons)
        stood = self._formulas(was, self.old, changed, same)
        stand = self._formulas(now, self.new, changed, same)
        if stood != stand:
            moved = [one for _at, one in stood] == [one for _at, one in stand]
            reasons.append(say("the displayed formulas in it stand in other places") if moved else
                           say("the displayed formulas in it are not the same"))  # fmt: skip
        return reasons, of_a_command

    def displays_unlike(self, was: Display, now: Display) -> list[str]:
        """Why two tables or figures whose captions and cells read the same are not. Their words
        are not compared here: a caption is the same in other capitals."""
        captions = not was.prints_as(now)
        stood, stands = ("\n".join([*one.marked_texts()][not captions :]) for one in (was, now))
        changed = self._changed_in(stood, stands)
        each = [[one for _name, one in self._each(text, commands, changed) if one]
                for text, commands in ((stood, self.old), (stands, self.new))]  # fmt: skip
        # Or a star is typed in one of them and a command's in the other.
        same = each[0] == each[1] or self.printed(stood, self.old, changed, stars=True) == (
            self.printed(stands, self.new, changed, stars=True))  # fmt: skip
        return self._why(stood, stands, changed, same)

    def _each(self, text: str, commands: Commands, apart: Iterable[str]) -> list[tuple[str, str]]:
        """The commands counted in a marked text, in order, each with what it stands for; those
        `apart` with none. Not a plain one that prints words, which are compared as the text's."""
        return [(mark[1], "" if mark[1] in apart else self._stands_for(mark[1], commands))
                for mark in _MARKS.finditer(text) if mark[1] in self.counted
                and not (_is_plain(mark) and _says_words(mark[1], commands))]  # fmt: skip

    def _changed_in(self, was: str, now: str) -> tuple[str, ...]:
        """The commands that both texts use and that do not stand for the same in both, where
        they stand: in a formula a letter in another font is another."""
        stood, there = set(used(was)), set(used_in_formulas(was)) & set(used_in_formulas(now))
        return tuple(name for name in dict.fromkeys(used(now)) if name in stood and (
            name in self.counted and name in self._otherwise
            or name in there and name in self._otherwise_in_formulas))  # fmt: skip

    def _why(self, was: str, now: str, changed: tuple[str, ...], same: bool) -> list[str]:
        """What is said of the commands of two texts: those that changed, and, where the others do
        not print the `same`, those."""
        return [*([] if same else [self._other_commands(was, now, changed)]),
                *self.stands_otherwise(changed)]  # fmt: skip

    def stands_otherwise(self, changed: Sequence[str]) -> list[str]:
        if not changed:
            return []
        return [say("what {commands} stands for in it is not the same" if len(changed) == 1 else
                    "what {commands} stand for in it is not the same",
                    commands=_names_said(changed))]  # fmt: skip

    def _other_commands(self, was: str, now: str, changed: tuple[str, ...]) -> str:
        """How the commands of two texts differ, those that changed aside: those one has and the
        other has nothing like, or else their places."""
        stood, stand = self._each(was, self.old, changed), self._each(now, self.new, changed)
        gone = Counter(one for _name, one in stood if one) - Counter(one for _name, one in stand)
        come = Counter(one for _name, one in stand if one) - Counter(one for _name, one in stood)
        if not gone and not come:
            return say("the commands of the authors' own in it stand in other places")
        return say("not the same commands of the authors' own: {was} in v1, {now} in v2",
                   was=_names_said([*dict.fromkeys(name for name, one in stood if one in gone)]),
                   now=_names_said([*dict.fromkeys(name for name, one in stand if one in come)]),
                   )  # fmt: skip

    def _formulas(self, text: str, commands: Commands, changed: Sequence[str],
                  same: bool) -> list[tuple[str, str]]:  # fmt: skip
        """Each displayed formula of a marked text as it prints, with what is printed between the
        one before and it, its spaces and its stars aside: a command beside a bracket, a colour
        one of them, parts no words. Where the commands of the two texts are not the `same`, which
        is said apart, the words alone say where it stands. Those that `changed` stand by their
        names."""
        from manuscript_guard.gates.revision import as_quoted

        def stands(typed: re.Match[str]) -> str:
            name = typed[1]
            if name is None or name not in commands or name in changed:
                return typed[0]
            symbols = self._in_a_formula(name, commands)
            return f" {self._stands_for(name, commands) if symbols is None else symbols} "

        found, at = [], 0
        for mark in _MARKS.finditer(text):
            if mark[2] is not None:
                words = text[at : mark.start()]
                before = self.printed(words, commands, changed) if same else (
                    as_quoted(unmarked(words)))  # fmt: skip
                formula = _TYPED.sub(stands, _uncoloured(mark[2], commands))
                found.append((re.sub(r"[\s*]+", "", before), _without_idle(formula)))
                at = mark.end()
        return found

    def changed(self, was: Iterable[str], now: Iterable[str]) -> list[Changed]:
        """Each command that both lists of marked texts use and that stands for something else in
        v2, or that uses one that does, each said once."""
        was, now = list(was), list(now)
        stood = {name for text in was for name in used(text)}
        there = {name for text in was for name in used_in_formulas(text)}
        there &= {name for text in now for name in used_in_formulas(text)}
        found, seen = [], set()
        for name in dict.fromkeys(name for text in now for name in used(text)):
            otherwise = self._otherwise_in_formulas if name in there else self._otherwise
            left = [name] if name in there or name in self.counted and name in stood else []
            while left:
                one = left.pop(0)
                if one in seen or one not in otherwise:
                    continue
                seen.add(one)
                restyled = one in self._restyled
                left += (*self.new.within(one), *self.old.within(one)) if restyled else (
                    self._within(one))  # fmt: skip
                stood_for, stands_for = ((_typed_alone if restyled else _is)(one, each)
                                         for each in (self.old, self.new))  # fmt: skip
                if stood_for != stands_for:
                    command = f"\\{one}" if one == name else say(
                        "{command}, which {user} uses,", command=f"\\{one}",
                        user=f"\\{name}")  # fmt: skip
                    said = _differs(command, stood_for, stands_for)
                    found.append(Changed(one, said, one in self.new))
        return found


def _without_idle(formula: str) -> str:
    """A formula without what prints nothing in one, its spaces among it."""
    formula = " ".join(_ENDED.sub(r"\1 ", _NO_SYMBOL.sub(" ", formula)).split())
    if re.search(_SETS_WORDS, _IDLE.sub("", formula)):
        return formula  # words in braces within braces, whose spaces are not told apart here
    return _IDLE.sub(lambda one: one[1] or "", formula)


def _uncoloured(formula: str, commands: Commands) -> str:
    """A formula without the colours in it, those a command of the authors' own gives among them:
    what is new is coloured in one version and not in the next."""
    at = 0
    while (found := _TYPED.search(formula, at)) is not None:
        start, at, name = found.start(), found.end(), found[1]
        takes = {"color": 0, "textcolor": 1}.get(name, commands.colours(name))
        if takes is None:
            continue
        end = _GAP.match(formula, at).end()
        if name in ("color", "textcolor"):  # the colour itself
            end = _past(formula, _past(formula, end, "[]"), "{}")
        if takes and not formula.startswith("{", end):
            continue
        formula = f"{formula[:start]} {formula[end:]}"
        at = start
        opened = start + 1 if takes else len(formula[:start].rstrip()) - 1
        if takes or (opened >= 0 and formula[opened] == "{"
                     and not _TAKES_AN_ARGUMENT.search(formula[:opened])):  # fmt: skip
            formula, at = _ungrouped(formula, opened), opened
    return formula


def _past(text: str, at: int, pair: str) -> int:
    """Past what stands between two brackets at `at`, and the spaces after; `at` where none do."""
    from manuscript_guard.text.latex.structure import _closing

    return _GAP.match(text, _closing(text, at, *pair)).end() if text.startswith(pair[0], at) else at


def _ungrouped(formula: str, opened: int) -> str:
    """A formula without the braces that open at `opened` and only group; they stay where a power
    or an index is of all that they hold."""
    from manuscript_guard.text.latex.structure import _closing

    closed = _closing(formula, opened)
    held = formula[opened + 1 : closed - 1].strip()
    if formula[closed:].lstrip().startswith(("^", "_")) and not _ONE_SYMBOL.fullmatch(held):
        return formula
    return f"{formula[:opened]} {held} {formula[closed:]}"


#: What a command is in a version: whether it is given as what it prints, and that, or else each
#: body it is defined with and each definition as typed; None where no file there defines it.
_Is = tuple[bool, tuple[str, ...], tuple[str, ...]]


def _is(name: str, commands: Commands) -> _Is | None:
    if name not in commands:
        return None
    prints = commands.prints(name)
    if prints is not None:
        return True, (prints,), (prints,)
    return _typed_alone(name, commands)


def _typed_alone(name: str, commands: Commands) -> _Is:
    """What a command is by its definitions alone, whatever it prints."""
    return False, commands.bodies(name), commands.typed(name)


def _differs(command: str, was: _Is | None, now: _Is | None) -> str:
    if was is None or now is None:
        prints, bodies, _typed = was or now
        here, there = ("v2", "v1") if was is None else ("v1", "v2")
        return say("{command} prints {what} in {here} and is not defined in the files of {there}"
                   if prints else
                   "{command} is defined as {what} in {here} and not in the files of {there}",
                   command=command, what=_each(bodies), here=here, there=there)  # fmt: skip
    (printed, bodies_was, typed_was), (prints, bodies_now, typed_now) = was, now
    if not printed and not prints and set(typed_was) == set(typed_now):
        if typed_was[-1] != typed_now[-1]:
            return say("{command} is defined more than once, the last time as {was} in v1 and as "
                       "{now} in v2", command=command, was=_each(typed_was[-1:]),
                       now=_each(typed_now[-1:]))  # fmt: skip
        return say("{command} is defined as {bodies} in both versions, in another order",
                   command=command, bodies=_each(tuple(dict.fromkeys(typed_was))))  # fmt: skip
    if bodies_was == bodies_now and printed == prints:  # they differ in what stands before it
        bodies_was, bodies_now = typed_was, typed_now
    before, after = _each(bodies_was), _each(bodies_now)
    if printed and prints:
        return say("{command} prints {was} in v1 and {now} in v2", command=command, was=before,
                   now=after)  # fmt: skip
    if printed:
        return say("{command} prints {was} in v1 and is defined as {now} in v2", command=command,
                   was=before, now=after)  # fmt: skip
    if prints:
        return say("{command} is defined as {was} in v1 and prints {now} in v2", command=command,
                   was=before, now=after)  # fmt: skip
    return say("{command} is defined as {was} in v1 and as {now} in v2", command=command,
               was=before, now=after)  # fmt: skip
