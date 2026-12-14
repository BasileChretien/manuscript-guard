"""Reading numbers out of source code, with enough context to judge them.

Prose tokenising is useless here. A figure script is full of numbers that are obviously
not claims — `size = 2`, `dpi = 300`, `alpha = 0.7` — and a checker that reports them all
gets switched off within a day. What distinguishes them is not their value but their
syntactic position, so this module records where each number sits: inside a string, or in
code as an argument to some named parameter, inside some chain of enclosing calls.

The lexer is deliberately small. It needs to know three things — where strings are, where
comments are, and what brackets and named arguments enclose a given number — and a full
parser for two languages would be a great deal of machinery for those three answers. One
more is read from its tokens, not by it: which argument of each enclosing call a literal
sits in, by the name it is passed under or its place among those passed by none, so that a
gate can tell the pattern of `sub("[0-9]", "", x)` from its replacement (Drug_Japan D12).
"""

from __future__ import annotations

import keyword
import re
from dataclasses import dataclass, field

PYTHON = "python"
R = "r"

_LINE_COMMENT = {PYTHON: "#", R: "#"}
#: What quotes a name: R's backtick, `` `[` `` and `` `my var` ``.
_NAME_QUOTE = {R: "`"}
_IDENT = re.compile(r"[A-Za-z_.][A-Za-z0-9_.]*")
_NUMBER = re.compile(r"(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?[LjJ]?")
_STRING_PREFIX = re.compile(r"(?:[rRbBuUfF]{0,3})$")

LANGUAGE_BY_SUFFIX = {
    ".py": PYTHON,
    ".r": R,
    ".rmd": R,
    ".qmd": R,
}


@dataclass(frozen=True)
class Token:
    kind: str  # "code" | "string" | "comment" | "number"
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class Argument:
    """Which argument of an enclosing bracket's call a literal sits in: the call's name, the
    name the argument is passed under, or, passed under none, its place among the arguments
    passed under none (from 0), and the names its call's arguments are passed under. A call's
    formal argument is then found as R and Python find it: by its name, or as the first of
    the formals not passed by name. A key of a Python dictionary's literal, `{"hjust": ...}`,
    is read as the name its value is passed under. A call R pipes a value into, the
    `str_replace("x", "5 cases")` of `labels |> str_replace("x", "5 cases")`, takes that
    value as its first argument passed under no name, so that the first written fills the
    second formal (`piped`, round 1 of #1021). `keyed` says the literal follows an `=` after a
    string, the value of `c("x" = "5 cases")`, which R names by the string."""

    call: str | None
    name: str | None = None
    position: int | None = None
    named: frozenset[str] = frozenset()
    piped: bool = False
    keyed: bool = False

    def formal(self, formals: tuple[str, ...]) -> str | None:
        """The formal argument of `formals`, a call's in the order of its signature, that this
        one fills; None where it fills none of them."""
        if self.name is not None:
            return self.name
        free = [formal for formal in formals if formal not in self.named][self.piped :]
        if self.position is None or self.position >= len(free):
            return None
        return free[self.position]


@dataclass(frozen=True)
class CodeNumber:
    """A numeric literal, with the syntactic context needed to classify it."""

    text: str
    start: int
    end: int
    line: int
    line_text: str
    in_string: bool
    names: tuple[str, ...] = field(default=())
    # Offset of this literal within `line_text`. Needed because a line can hold several
    # numbers sharing a digit string, and a checker that matches them by text rather than
    # by position judges the wrong one.
    col: int = 0
    # For a number inside a string, what the string holds between its quotes: "grey50" for
    # the 50 of `colour = "grey50"`, so that a check can tell a colour's name from a label.
    string: str | None = None
    # The number is the whole subscript of a bracket after a name, a call or another
    # subscript: the 1 of `edges[1]`, `fits[[1]]`, `edges[-1]`. An index, in either language.
    subscript: bool = False
    # The number is 0 (or 0L), compared by `==` or `!=` with a process's exit status: a name
    # assigned from `system2()`, `system()`, `os.system()` or `subprocess.call()`, from a
    # `.returncode`, or from the `$status` of a run (`_RUN_CALLS`), the run's own `$status`,
    # or any of those written in place (`_exit_statuses`).
    exit_status: bool = False
    # Which argument of each enclosing bracket the literal sits in, outermost first, as
    # `names` is: the chain of `sub(paste0("^", "[0-9]"), "", x)`'s 0 is sub's argument 0 and
    # then paste0's argument 1.
    arguments: tuple[Argument, ...] = field(default=())

    @property
    def context(self) -> str:
        return " > ".join(reversed(self.names)) if self.names else "(top level)"


def lex(text: str, language: str) -> list[Token]:
    """Split source into strings, comments and code atoms."""
    comment_char = _LINE_COMMENT[language]
    tokens: list[Token] = []
    i, n = 0, len(text)

    while i < n:
        ch = text[i]

        if ch in " \t\r\n":
            i += 1
            continue

        if ch == comment_char:
            end = text.find("\n", i)
            end = n if end == -1 else end
            tokens.append(Token("comment", text[i:end], i, end))
            i = end
            continue

        # In R a backtick quotes a name, `[`, `%in%`, `my var`, read to its closing backtick
        # as a string is: one name, whose characters open no bracket. Read a character at a
        # time, the `[` of `vapply(parts, `[`, "", 1)` opened a call that never closed, and
        # every later number of the script was data typed into data.frame() (Drug_Japan D9).
        if ch in "\"'" or ch == _NAME_QUOTE.get(language):
            start = i
            triple = language == PYTHON and text[i : i + 3] in ('"""', "'''")
            quote = text[i : i + 3] if triple else ch
            i += len(quote)
            while i < n:
                if text[i] == "\\":
                    i += 2
                    continue
                if text.startswith(quote, i):
                    i += len(quote)
                    break
                i += 1
            i = min(i, n)
            if ch == _NAME_QUOTE.get(language):
                tokens.append(Token("code", text[start:i], start, i))
                continue
            # Triple-quoted strings are documentation in practice, and a docstring that
            # mentions a gate name or a version is not a number the figure draws.
            tokens.append(Token("docstring" if triple else "string", text[start:i], start, i))
            continue

        match = _NUMBER.match(text, i)
        if match and not (i > 0 and (text[i - 1].isalnum() or text[i - 1] == "_")):
            tokens.append(Token("number", match.group(0), i, match.end()))
            i = match.end()
            continue

        match = _IDENT.match(text, i)
        if match:
            tokens.append(Token("code", match.group(0), i, match.end()))
            i = match.end()
            continue

        # R's assignment arrow is two characters and must not split.
        if text.startswith("<-", i) or text.startswith("->", i):
            tokens.append(Token("code", text[i : i + 2], i, i + 2))
            i += 2
            continue

        tokens.append(Token("code", ch, i, i + 1))
        i += 1

    return tokens


def _line_of(text: str, offset: int) -> tuple[int, str, int]:
    """Line number, the line itself, and the offset of `offset` within it."""
    start = text.rfind("\n", 0, offset) + 1
    end = text.find("\n", offset)
    if end == -1:
        end = len(text)
    return text.count("\n", 0, offset) + 1, text[start:end], offset - start


def numbers_in(text: str, language: str) -> list[CodeNumber]:
    """Every numeric literal in the source, in code and inside strings.

    Enclosing context is built with a bracket stack in one forward pass: each open bracket
    pushes a frame remembering the function it belongs to and the named argument currently
    being filled. A number then inherits the names of every frame it sits inside, so
    `scale_y_log10(breaks = c(0.5, 1, 2))` gives the 0.5 the chain c > breaks >
    scale_y_log10, and one look-up against the presentation list settles it. Beside it, each
    frame keeps which argument of its call is being read (`Argument`), by the name it is
    passed under or its place among those passed under none.
    """
    tokens = lex(text, language)
    # What a subscript and a comparison are read in: the code, without its comments.
    code = [token for token in tokens if token.kind not in ("comment", "docstring")]
    at = {token.start: index for index, token in enumerate(code)}
    statuses = _exit_statuses(code)
    named, passing = _passed_names(code, language)
    found: list[CodeNumber] = []

    stack: list[list[str | None]] = []  # [function, current named argument]
    calls: list[_Open] = []  # the same brackets, with the argument of each being read
    target: str | None = None  # name being assigned at statement level

    for index, token in enumerate(tokens):
        if token.kind in ("comment", "docstring"):
            continue

        if token.kind == "string":
            for match in _NUMBER.finditer(token.text):
                offset = token.start + match.start()
                line, line_text, col = _line_of(text, offset)
                found.append(
                    CodeNumber(
                        text=match.group(0),
                        start=offset,
                        end=offset + len(match.group(0)),
                        line=line,
                        line_text=line_text,
                        in_string=True,
                        names=_names(stack, target),
                        col=col,
                        string=_between_quotes(token.text),
                        arguments=tuple(open_.argument() for open_ in calls),
                    )
                )
            continue

        if token.kind == "number":
            line, line_text, col = _line_of(text, token.start)
            found.append(
                CodeNumber(
                    text=token.text,
                    start=token.start,
                    end=token.end,
                    line=line,
                    line_text=line_text,
                    in_string=False,
                    names=_names(stack, target),
                    col=col,
                    subscript=_whole_subscript(code, at[token.start]),
                    exit_status=_compared_with_a_status(code, at[token.start], statuses),
                    arguments=tuple(open_.argument() for open_ in calls),
                )
            )
            continue

        text_ = token.text
        if at[token.start] in passing and calls:
            calls[-1].name = passing[at[token.start]]
        elif calls and _keys(code, at[token.start]):
            calls[-1].keyed = True
        if text_ in "([{":
            previous = tokens[index - 1] if index else None
            function = _identifier(previous)
            stack.append([function, None])
            calls.append(_Open(function, named.get(at[token.start], frozenset()),
                               piped=language == R and _piped(code, at[token.start])))
        elif text_ in ")]}":
            if stack:
                stack.pop()
                calls.pop()
        elif text_ == ",":
            if stack:
                stack[-1][1] = None
                calls[-1].next_argument()
        elif text_ in ("=", "<-", ":="):
            previous = tokens[index - 1] if index else None
            name = _identifier(previous)
            if stack:
                stack[-1][1] = name
            else:
                target = name

    return found


@dataclass
class _Open:
    """A bracket `numbers_in` is inside: its call, the names its arguments are passed under,
    and the argument being read, by its name or its place among those passed under none."""

    call: str | None
    named: frozenset[str]
    name: str | None = None
    position: int = 0
    piped: bool = False
    keyed: bool = False

    def next_argument(self) -> None:
        """A comma: the argument read is done, and the next one is passed under no name yet."""
        if self.name is None:
            self.position += 1
        self.name = None
        self.keyed = False

    def argument(self) -> Argument:
        return Argument(self.call, self.name,
                        None if self.name is not None else self.position, self.named,
                        piped=self.piped, keyed=self.keyed)  # fmt: skip


#: The pipes that pass what stands before them to the call after them as its first argument
#: passed under no name: R's own and magrittr's.
_PIPES = (("|", ">"), ("%", ">", "%"))
#: What stands for the piped value where the call takes it elsewhere: magrittr's dot, which
#: may be passed under no name, and R's underscore, passed under one.
_PLACEHOLDERS = frozenset({".", "_"})


def _piped(code: list[Token], index: int) -> bool:
    """Whether the call whose bracket is at `index` in `code` stands after a pipe of `_PIPES`,
    by its name or by `package::name`, and takes the value piped as its first argument: none
    of its arguments is a placeholder (`_PLACEHOLDERS`), alone or after a name's `=`."""
    at = index - 1
    if at < 0 or _identifier(code[at]) is None:
        return False
    colons = 0
    while _text(code, at - 1 - colons) == ":":
        colons += 1
    if colons in (2, 3):
        at -= colons + 1
    if not any(tuple(_text(code, at - len(pipe) + k) for k in range(len(pipe))) == pipe
               for pipe in _PIPES):  # fmt: skip
        return False
    depth, argument = 0, []
    for k in range(index + 1, len(code)):
        text = _text(code, k)
        if depth == 0 and text in (",", ")"):
            if argument[-1:] and argument[-1] in _PLACEHOLDERS and argument[-2:-1] in ([], ["="]):
                return False
            if text == ")":
                break
            argument = []
            continue
        depth += (text in ("(", "[", "{")) - (text in (")", "]", "}"))
        argument.append(text)
    return True


def _keys(code: list[Token], index: int) -> bool:
    """Whether the token at `index` is an `=` that names an argument by the string before it,
    straight after a bracket or a comma: the `=` of `c("x" = "5 cases")`."""
    return (_assigns(code, index) and _text(code, index) == "=" and index >= 2
            and code[index - 1].kind == "string" and _text(code, index - 2) in ("(", ","))


def _passed_names(
    code: list[Token], language: str
) -> tuple[dict[int, frozenset[str]], dict[int, str]]:
    """The names each bracket's arguments are passed under, by the bracket's index in `code`,
    and the name that each token passing one passes, by its index. An argument is passed
    under a name by an `=` that assigns, straight after its bracket or a comma, with a name
    before it (`f(x = 1)`, ``f(`n cases` = 1)``), and in Python by a `:` after a string
    straight after a brace or a comma (`{"hjust": 1}`)."""
    named: dict[int, set[str]] = {}
    passing: dict[int, str] = {}
    open_: list[list[int]] = []  # [index of the bracket, index of it or of its last comma]
    for index in range(len(code)):
        text = _text(code, index)
        if text in ("(", "[", "{"):
            named[index] = set()
            open_.append([index, index])
        elif text in (")", "]", "}"):
            if open_:
                open_.pop()
        elif text == "," and open_:
            open_[-1][1] = index
        elif open_ and open_[-1][1] == index - 2:
            name = None
            if text == "=" and _assigns(code, index):
                name = _identifier(code[index - 1])
            elif (text == ":" and language == PYTHON and code[index - 1].kind == "string"
                  and _text(code, open_[-1][0]) == "{"):  # fmt: skip
                name = _between_quotes(code[index - 1].text)
            if name:
                passing[index] = name
                named[open_[-1][0]].add(name)
    return {index: frozenset(names) for index, names in named.items()}, passing


def _identifier(token: Token | None) -> str | None:
    """The token's text when it is a bare identifier, or what R's backticks quote, the
    `n cases` of `` `n cases` ``; otherwise None."""
    if token is None or token.kind != "code":
        return None
    if len(token.text) > 2 and token.text[0] == token.text[-1] == "`":
        return token.text[1:-1]
    return token.text if _IDENT.fullmatch(token.text) else None


def _between_quotes(literal: str) -> str:
    """What a string literal holds: its text without the quotes around it."""
    quote = literal[:1]
    return literal[1:-1] if len(literal) > 1 and literal.endswith(quote) else literal[1:]


#: Words before a bracket that open no subscript: `x in [1]`, `return [1]`, `else [1]`.
#: Python's soft keywords (`match`, `case`, `type`) are names as often as not, and the
#: tokens do not say which (round 2 of #817): they are read as names, so `case [3]:` is taken
#: for an index (Known gaps).
_KEYWORDS = frozenset(keyword.kwlist) | {"function", "repeat", "next", "break", "print"}
#: What makes the name after it a field's, whatever word it is: R's `d$class`, `obj@class`.
_FIELD = ("$", "@")


def _text(tokens: list[Token], index: int) -> str | None:
    """The code token's text at `index`; None out of range, or for a string or a number."""
    if 0 <= index < len(tokens) and tokens[index].kind == "code":
        return tokens[index].text
    return None


def _whole_subscript(tokens: list[Token], index: int) -> bool:
    """Whether the number at `index` is all a subscript holds, signed or not: `x[1]`,
    `x[-1]`, `x[[2]]`, `f(x)[1]`, `rows[0][1]`. A bracket after anything but a name, a call
    or another subscript is a list (`ticks = [1]`), and its number is read as before."""
    opener = index - 1
    if _text(tokens, opener) in ("-", "+"):
        opener -= 1
    if _text(tokens, opener) != "[" or _text(tokens, index + 1) != "]":
        return False
    owner = opener - 1
    if _text(tokens, owner) == "[":  # R's `x[[2]]`
        if _text(tokens, index + 2) != "]":
            return False
        owner -= 1
    before = _text(tokens, owner)
    if before in (")", "]"):
        return True
    if owner < 0 or _identifier(tokens[owner]) is None:
        return False
    # A name after `$` or `@` is a field's, whatever word it is: `d$class[1]`.
    return before not in _KEYWORDS or _text(tokens, owner - 1) in _FIELD


#: The calls whose value is the exit status of the process they ran, in R and in Python.
_STATUS_CALLS = frozenset({"system", "system2", "base::system", "base::system2", "os.system",
                           "subprocess.call"})  # fmt: skip
#: The calls whose value is a run of a process, whose `$status` is its exit status: processx's
#: `run()`, written with its package or after `library(processx)`, sys's `exec_internal()`
#: and callr's `rcmd()`, `rcmd_safe()` and `rscript()` (round 2 of #817).
_RUN_CALLS = frozenset({"processx::run", "run", "sys::exec_internal", "callr::rcmd",
                        "callr::rcmd_safe", "callr::rscript"})  # fmt: skip
#: A zero as an exit status is written: R's integer, and the number of either language.
_ZERO = frozenset({"0", "0L"})


@dataclass(frozen=True)
class _Statuses:
    """The names a script assigns an exit status to (`status <- system2(...)`), and those it
    assigns a run to (`res <- processx::run(...)`), whose `$status` is one."""

    names: frozenset[str] = frozenset()
    runs: frozenset[str] = frozenset()


def _matching(tokens: list[Token], index: int, step: int) -> int | None:
    """The index of the bracket that closes (`step` 1) or opens (`step` -1) the one at
    `index`; None where there is none."""
    depth = 0
    while 0 <= index < len(tokens):
        text = _text(tokens, index)
        if text in ("(", "[", "{"):
            depth += step
        elif text in (")", "]", "}"):
            depth -= step
        if depth == 0:
            return index
        index += step
    return None


def _called(tokens: list[Token], opener: int) -> str | None:
    """The name of the call whose `(` is at `opener`, with its package where it is written
    `processx::run`."""
    name = _identifier(tokens[opener - 1]) if opener > 0 else None
    if name is None:
        return None
    if _text(tokens, opener - 2) == ":" and _text(tokens, opener - 3) == ":":
        package = _identifier(tokens[opener - 4]) if opener > 3 else None
        return f"{package}::{name}" if package else name
    return name


def _status_field(tokens: list[Token], index: int, statuses: _Statuses) -> bool:
    """Whether the operand ends at `index` in a process's status: `proc.returncode`,
    `subprocess.run(...).returncode`, and the `$status` of a run, a name assigned one
    (`res$status`) or written in place (`processx::run(...)$status`). Another `$status` is a
    column's or a list's, a survival model's censoring (round 1 of #817)."""
    text = _text(tokens, index)
    if text is None:
        return False
    if text.endswith(".returncode"):
        return True
    if text != "status" or _text(tokens, index - 1) != "$":
        return False
    owner = _text(tokens, index - 2)
    if owner == ")":
        opener = _matching(tokens, index - 2, -1)
        return opener is not None and _called(tokens, opener) in _RUN_CALLS
    return owner in statuses.runs


def _ends_in_a_status(tokens: list[Token], index: int, statuses: _Statuses) -> bool:
    """Whether the operand of a comparison that ends at `index` is an exit status."""
    text = _text(tokens, index)
    if text == ")":
        opener = _matching(tokens, index, -1)
        return opener is not None and _called(tokens, opener) in _STATUS_CALLS
    return _status_field(tokens, index, statuses) or (
        text in statuses.names and _text(tokens, index - 1) not in ("$", "."))


def _call_at(tokens: list[Token], index: int) -> tuple[str | None, int | None]:
    """The call that opens at `index`, `run(` or `processx::run(`: its name and the index of
    its closing bracket; (None, None) where no call opens there."""
    if index >= len(tokens) or _identifier(tokens[index]) is None:
        return None, None
    after = index + 1
    if _text(tokens, after) == ":" and _text(tokens, after + 1) == ":":
        after += 3
    if _text(tokens, after) != "(":
        return None, None
    return _called(tokens, after), _matching(tokens, after, 1)


def _starts_a_status(tokens: list[Token], index: int, statuses: _Statuses) -> bool:
    """Whether the expression that opens at `index` is an exit status: a status call, a
    run's `$status`, a `.returncode`, or a name holding one or a run."""
    if index >= len(tokens) or _identifier(tokens[index]) is None:
        return False
    called, closer = _call_at(tokens, index)
    if called is not None:
        if closer is None:
            return False
        following = _text(tokens, closer + 1)
        if following == "$":
            return _text(tokens, closer + 2) == "status" and called in _RUN_CALLS
        if following is not None and following.startswith(".returncode"):
            return following == ".returncode"
        return called in _STATUS_CALLS
    if _text(tokens, index + 1) == "$":
        return _text(tokens, index + 2) == "status" and tokens[index].text in statuses.runs
    return tokens[index].text.endswith(".returncode") or tokens[index].text in statuses.names


def _starts_a_run(tokens: list[Token], index: int) -> bool:
    """Whether the expression that opens at `index` is a run, and no more: `processx::run(...)`
    with nothing read off it."""
    called, closer = _call_at(tokens, index)
    if called not in _RUN_CALLS or closer is None:
        return False
    following = _text(tokens, closer + 1) or ""
    return following not in ("$", "[") and not following.startswith(".")


def _assigns(tokens: list[Token], index: int) -> bool:
    """Whether the token at `index` assigns: `<-`, `:=`, or an `=` that is no part of `==`,
    `!=`, `<=` or `>=`."""
    text = _text(tokens, index)
    if text in ("<-", ":="):
        return True
    return text == "=" and _text(tokens, index - 1) not in ("!", "=", "<", ">") and \
        _text(tokens, index + 1) != "="  # fmt: skip


def _assigned(tokens: list[Token], index: int) -> str | None:
    """The name the assignment at `index` assigns to: the name before it; None where no name
    stands there. An annotated assignment, `rc: int = ...`, is read as assigning to its type:
    the tokens hold no line breaks, so a block's colon (`try:`, `if ok:`) followed by `rc =`
    reads as an annotation too, and the reading that took the name before the colon took
    `try` (round 2 of #817; Known gaps)."""
    if index < 1 or _identifier(tokens[index - 1]) is None:
        return None
    return tokens[index - 1].text


def _exit_statuses(tokens: list[Token]) -> _Statuses:
    """The names the script assigns an exit status or a run to, at the top level or inside
    braces, a function's body, `local({ })` or `tryCatch({ })`: `status <- system2(...)`,
    `code = subprocess.run(...).returncode`, `res <- processx::run(...)`. A name given one as a
    call's argument (`f(status = system2(...))`) is the call's, not the script's."""
    names: set[str] = set()
    runs: set[str] = set()
    brackets: list[str] = []
    for index in range(len(tokens)):
        text = _text(tokens, index)
        if text in ("(", "[", "{"):
            brackets.append(text)
        elif text in (")", "]", "}"):
            if brackets:
                brackets.pop()
        elif _assigns(tokens, index) and (not brackets or brackets[-1] == "{"):
            name = _assigned(tokens, index)
            if name is None or index + 1 >= len(tokens):
                continue
            if _starts_a_status(tokens, index + 1, _Statuses(frozenset(names), frozenset(runs))):
                names.add(name)
            elif _starts_a_run(tokens, index + 1):
                runs.add(name)
    return _Statuses(frozenset(names), frozenset(runs))


def _compared_with_a_status(tokens: list[Token], index: int, statuses: _Statuses) -> bool:
    """Whether the number at `index` is a zero compared, by `==` or `!=`, with an exit
    status, on either side: `status != 0`, `0 != status`, `system2(...) == 0L`."""
    if tokens[index].text not in _ZERO:
        return False
    if _text(tokens, index - 1) == "=" and _text(tokens, index - 2) in ("!", "="):
        return _ends_in_a_status(tokens, index - 3, statuses)
    if _text(tokens, index + 1) in ("!", "=") and _text(tokens, index + 2) == "=":
        return index + 3 < len(tokens) and _starts_a_status(tokens, index + 3, statuses)
    return False


def _names(stack: list[list[str | None]], target: str | None) -> tuple[str, ...]:
    names: list[str] = []
    for function, argument in stack:
        if argument:
            names.append(argument)
        if function:
            names.append(function)
    if target:
        names.append(target)
    return tuple(names)


def language_of(suffix: str) -> str | None:
    return LANGUAGE_BY_SUFFIX.get(suffix.lower())


#: The suffixes of a document whose code is in its chunks: R Markdown's and Quarto's.
CHUNKED = (".rmd", ".qmd")
#: A fence's opening line: what stands before it, a block quote's `>` among it as knitr takes
#: it (`> ```{r}`), the fence, and what follows the fence.
_FENCE = re.compile(r"^(?P<before>[ \t>]*)(?P<fence>`{3,}|~{3,})(?P<rest>.*)$")
#: What follows the fence of a chunk that runs: `{r}`, `{r, echo=FALSE}`, `{python}`, read to
#: its last brace as knitr reads it, so that an option holding one (`fig.cap="$\hat{\beta}$"`)
#: ends nothing. A block fenced `r` or `{.r}` is shown and not run.
_CHUNK = re.compile(r"[ \t]*\{[ \t]*([A-Za-z]+)\b.*\}[ \t]*")
_CHUNK_LANGUAGES = {"r": R, "python": PYTHON}


def chunks(text: str) -> dict[str, str]:
    """The code of an R Markdown or Quarto file, R's and Python's, each as the file with
    every line that is not that language's code blank, so that a line is the file's. A
    chunk is a fenced block whose fence opens `{r` or `{python`; a block fenced otherwise
    is shown, not run, and is not read; nor is the prose, or code written inline. What
    stands before a chunk's fence, a block quote's `>` or an indent, is taken off each of
    its lines that opens with it, as knitr takes it off."""
    lines = text.split("\n")
    kept = {R: [""] * len(lines), PYTHON: [""] * len(lines)}
    fence: str | None = None
    before = ""
    language: str | None = None
    for number, line in enumerate(lines):
        if fence is None:
            if opened := _FENCE.match(line):
                fence, before = opened["fence"], opened["before"]
                chunk = _CHUNK.fullmatch(opened["rest"])
                language = _CHUNK_LANGUAGES.get(chunk.group(1).lower()) if chunk else None
            continue
        if re.fullmatch(rf"[ \t>]*{re.escape(fence)}{re.escape(fence[0])}*[ \t]*", line):
            fence = None
            continue
        if language:
            kept[language][number] = line[len(before) :] if line.startswith(before) else line
    return {name: "\n".join(lines) for name, lines in kept.items()}


def code_by_language(suffix: str, text: str) -> dict[str, str]:
    """A script's code by language, as its suffix says it holds it: the whole text in its
    language, or an R Markdown or Quarto file's chunks, each language's with every other
    line blank (`chunks`), where it has any; nothing for a suffix the lexer does not read."""
    if suffix.lower() in CHUNKED:
        return {language: code for language, code in chunks(text).items() if code.strip()}
    language = language_of(suffix)
    return {language: text} if language else {}


# What an author writes after the opening fence. Separate from the suffix table because a
# fence is tagged by language name, not by file extension: ```python, not ```.py.
LANGUAGE_BY_TAG = {
    "python": PYTHON,
    "py": PYTHON,
    "python3": PYTHON,
    "r": R,
    "rscript": R,
}


def language_of_tag(tag: str) -> str | None:
    return LANGUAGE_BY_TAG.get(tag.strip().lower())
