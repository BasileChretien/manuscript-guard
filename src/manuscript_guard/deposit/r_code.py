"""What R code loads of the project's own files, read without running it.

`source()` and `sys.source()`, the calls other packages give for a file (`CALLS`), a whole
folder (`tar_source`, `load_all`), a local module of box (`box::use(./module)`), and the
files a `lapply()` or a `for` hands to `source`, where they are written out or are the files
of one folder (`list.files("R")`). A path is worked out from strings, `file.path`, `here` and
the like, and from a name the code gives one such value and nothing else. Any other is said
to be one the code computes.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from manuscript_guard.gates.software import Token, _r_arguments, r_tokens
from manuscript_guard.said import say

from .code_places import Load, Place, above, joined, slashed

#: The calls that load a file: the argument that names it, what the call does with it, and
#: the packages it may be called from by name (`reticulate::source_python`).
CALLS: dict[str, tuple[str, str, frozenset[str]]] = {
    "source": ("file", say("sources"), frozenset({"base"})),
    "sys.source": ("file", say("sources"), frozenset({"base"})),
    "source_python": ("file", say("sources"), frozenset({"reticulate"})),
    "py_run_file": ("file", say("runs"), frozenset({"reticulate"})),
    "read_chunk": ("path", say("reads the code of"), frozenset({"knitr"})),
    "knit_child": ("input", say("knits"), frozenset({"knitr"})),
    "sourceCpp": ("file", say("compiles"), frozenset({"Rcpp"})),
}
#: The calls that load a folder: its argument, where it is left out, and what is loaded.
FOLDERS: dict[str, tuple[str, str, str, frozenset[str]]] = {
    "tar_source": ("files", "R", "deep", frozenset({"targets"})),
    "load_all": ("path", ".", "package", frozenset({"devtools", "pkgload"})),
}
#: The calls that hand each of a list to a function named in them.
APPLY = frozenset({"lapply", "sapply", "vapply", "mapply", "Map", "walk", "map", "future_lapply",
                   "future_walk", "future_map", "invisible_map", "llply", "l_ply"})  # fmt: skip
_FOR_FILES = frozenset({"list.files", "dir", "dir_ls"})
_JOINS = frozenset({"file.path", "path"})
_FROM_ROOT = frozenset({"here", "find_rstudio_root_file", "proj_path"})
_SAME = frozenset({"normalizePath", "path.expand", "path_expand", "path_abs", "path_real",
                   "as.character", "file", "enc2utf8"})  # fmt: skip
_MEMBER = (("op", "$"), ("op", "@"))
_NAMESPACE = (("op", "::"), ("op", ":::"))
_OPEN, _CLOSE = ("(", "[", "{"), (")", "]", "}")
_DEEPEST = 30


@dataclass(frozen=True)
class Files:
    """The R files of a folder, as a call lists them."""

    place: Place
    deep: bool


#: What an expression gives: one path, several, a folder's files, or nothing known.
Value = Place | tuple[Place, ...] | Files | None


@dataclass
class RCode:
    files: list[Load] = field(default_factory=list)
    computed: list[tuple[str, int]] = field(default_factory=list)


def _ends(tokens: list[Token], start: int) -> int | None:
    """Where the bracket opened just before `start` closes, or None where it does not."""
    depth = 0
    for at in range(start, len(tokens)):
        kind, value, _offset = tokens[at]
        if kind != "op":
            continue
        if value in _OPEN:
            depth += 1
        elif value in _CLOSE:
            if depth == 0:
                return at
            depth -= 1
    return None


def _named(arguments: list[list[Token]]) -> tuple[dict[str, list[Token]], list[list[Token]]]:
    """A call's arguments by name, and those it gives by place."""
    named: dict[str, list[Token]] = {}
    placed: list[list[Token]] = []
    for argument in arguments:
        if len(argument) > 2 and argument[0][0] in ("name", "string") and \
                argument[1][:2] == ("op", "="):  # fmt: skip
            named[argument[0][1]] = argument[2:]
        else:
            placed.append(argument)
    return named, placed


class _Reader:
    def __init__(self, text: str) -> None:
        self.text = text
        self.tokens = r_tokens(text)
        self.names = self._constants()
        self.code = RCode()

    # ------------------------------------------------------------------ a path's value

    def _continues(self, at: int) -> bool:
        """Whether the expression that ends just before token `at` goes on past it: an
        operator on the same line, and neither a separator nor a bracket that closes."""
        if at >= len(self.tokens):
            return False
        kind, value, offset = self.tokens[at]
        before = self.tokens[at - 1][2]
        if "\n" in self.text[before:offset]:
            # A string may itself hold a line break: the line the token ends on is not
            # known, and such a value is no path.
            return False
        return kind == "op" and value not in (",", ")", "}", "]", ";")

    def _expression(self, start: int) -> tuple[list[Token], int] | None:
        """The tokens of one string, name or call at `start`, and where it ends."""
        tokens, at = self.tokens, start
        if at >= len(tokens) or tokens[at][0] not in ("string", "name"):
            return None
        if tokens[at][0] == "name":
            while at + 2 < len(tokens) and tokens[at + 1][:2] in _NAMESPACE:
                at += 2
            if at + 1 < len(tokens) and tokens[at + 1][:2] == ("op", "("):
                closed = _ends(tokens, at + 2)
                if closed is None:
                    return None
                at = closed
        return tokens[start : at + 1], at + 1

    def _constants(self) -> dict[str, list[Token]]:
        """The names the code gives one value and no other: by an assignment, or as what a
        `for` goes through."""
        given: dict[str, list[Token] | None] = {}

        def bind(name: str, value: list[Token] | None) -> None:
            given[name] = None if name in given else value

        brackets: list[str] = []
        for at, (kind, value, _offset) in enumerate(self.tokens):
            if kind == "op" and value in _OPEN:
                brackets.append(value)
            elif kind == "op" and value in _CLOSE and brackets:
                brackets.pop()
            if kind not in ("name", "string"):
                continue
            after = self.tokens[at + 1][:2] if at + 1 < len(self.tokens) else None
            member = at and self.tokens[at - 1][:2] in _MEMBER
            if after in (("op", "<-"), ("op", "<<-")) or (
                    after == ("op", "=") and (not brackets or brackets[-1] == "{")):  # fmt: skip
                found = self._expression(at + 2)
                known = found is not None and not member and not self._continues(found[1])
                bind(value, found[0] if known else None)
            elif value == "for" and after == ("op", "("):
                self._for(at, bind)
            elif value == "function" and after == ("op", "("):
                closed = _ends(self.tokens, at + 2)
                for argument in _r_arguments(self.tokens, at + 2) or []:
                    if closed is not None and argument[0][0] == "name":
                        bind(argument[0][1], None)
            elif at > 1 and self.tokens[at - 1][:2] == ("op", "->"):
                bind(value, None)
        return {name: value for name, value in given.items() if value is not None}

    def _for(self, at: int, bind) -> None:
        tokens = self.tokens
        if at + 3 >= len(tokens) or tokens[at + 3][1] != "in":
            return
        found, closed = self._expression(at + 4), _ends(tokens, at + 2)
        whole = found is not None and found[1] == closed
        bind(tokens[at + 2][1], found[0] if whole else None)

    def value(self, given: list[Token], depth: int = 0) -> Value:
        if not given or depth > _DEEPEST:
            return None
        kind, text, _at = given[0]
        if len(given) == 1:
            if kind == "string":
                return Place(slashed(text.replace("\\\\", "\\")))
            return self.value(self.names.get(text, []), depth + 1) if kind == "name" else None
        start = 0
        while start + 2 < len(given) and given[start][0] == "name" and \
                given[start + 1][:2] in _NAMESPACE:  # fmt: skip
            start += 2
        if start + 1 >= len(given) or given[start][0] != "name" or \
                given[start + 1][:2] != ("op", "("):  # fmt: skip
            return None
        if _ends(given, start + 2) != len(given) - 1:
            return None
        return self._called(given[start][1], _r_arguments(given, start + 2) or [], depth)

    def _called(self, name: str, arguments: list[list[Token]], depth: int) -> Value:
        named, placed = _named(arguments)
        if name in _FOR_FILES:
            folder = self.value(named.get("path") or (placed[0] if placed else []), depth + 1) \
                if named.get("path") or placed else Place(".")  # fmt: skip
            deep = any(self._true(named.get(flag)) for flag in ("recursive", "recurse"))
            return Files(folder, deep) if isinstance(folder, Place) else None
        values = [self.value(argument, depth + 1) for argument in placed]
        if name == "c" and not named and values and all(isinstance(v, Place) for v in values):
            return tuple(values)
        if name == "getwd" and not arguments:
            return Place("")
        if any(not isinstance(value, Place) for value in values):
            return None
        if name in _JOINS and values and not named:
            return joined(values[0], *values[1:])
        if name in _FROM_ROOT and not named:
            return joined(Place("", anchored=True), *values)
        if name == "paste0" and values and not named or \
                name == "paste" and values and self._separator(named) is not None:  # fmt: skip
            if any(value.anchored for value in values[1:]):
                return None
            between = self._separator(named) or "" if name == "paste" else ""
            return Place(between.join(value.path for value in values), values[0].anchored)
        if name == "dirname" and len(values) == 1:
            return above(values[0])
        # `normalizePath("x", mustWork = TRUE)`, `file("x", encoding = "UTF-8")`.
        return values[0] if name in _SAME and len(values) == 1 else None

    def _separator(self, named: dict[str, list[Token]]) -> str | None:
        given = named.get("sep")
        if set(named) == {"sep"} and given and len(given) == 1 and given[0][0] == "string":
            return given[0][1] if given[0][1] in ("", "/") else None
        return None

    def _true(self, given: list[Token] | None) -> bool:
        return bool(given) and given[0][1] in ("TRUE", "T")

    # -------------------------------------------------------------- what the code loads

    def read(self) -> RCode:
        tokens = self.tokens
        for at, (kind, name, offset) in enumerate(tokens):
            if kind != "name" or at + 1 >= len(tokens) or tokens[at + 1][:2] != ("op", "("):
                continue
            before = tokens[at - 1][:2] if at else None
            if before in _MEMBER or (before == ("name", "function")):
                continue
            package = tokens[at - 2][1] if at > 1 and before in _NAMESPACE else None
            line = self.text.count("\n", 0, offset) + 1
            arguments = _r_arguments(tokens, at + 2)
            if arguments is None:
                continue
            if name in CALLS and package in (None, *CALLS[name][2]):
                self._file(name, arguments, line)
            elif name in FOLDERS and package in (None, *FOLDERS[name][3]):
                self._folder(name, arguments, line)
            elif name == "use" and package in ("box", "modules"):
                self._use(package, arguments, line)
            elif name in APPLY:
                self._apply(arguments, line)
        return self.code

    def _add(self, value: Value, line: int, verb: str, said: str) -> None:
        if isinstance(value, Files):
            # Which of the folder's files a pattern leaves out is not read: one the package
            # leaves out may be one of those.
            self.code.files.append(Load(value.place, line, verb, True,
                                        "deep" if value.deep else "flat"))  # fmt: skip
            return
        for place in value if isinstance(value, tuple) else (value,):
            if place is None:
                self.code.computed.append((said, line))
            elif "://" not in place.path:
                self.code.files.append(Load(place, line, verb))

    def _file(self, name: str, arguments: list[list[Token]], line: int) -> None:
        wanted, verb, _packages = CALLS[name]
        named, placed = _named(arguments)
        given = named.get(wanted) or (placed[0] if placed else None)
        if given is not None:
            self._add(self.value(given), line, verb,
                      say("{call}() of a path the code computes", call=name))  # fmt: skip

    def _folder(self, name: str, arguments: list[list[Token]], line: int) -> None:
        wanted, default, kind, _packages = FOLDERS[name]
        named, placed = _named(arguments)
        given = named.get(wanted) or (placed[0] if placed else None)
        value = Place(default) if given is None else self.value(given)
        for place in value if isinstance(value, tuple) else (value,):
            if isinstance(place, Place):
                one = "file" if kind == "deep" and place.path.lower().endswith(".r") else kind
                self.code.files.append(Load(place, line, say("loads"), kind=one))
            else:
                self.code.computed.append(
                    (say("{call}() of a path the code computes", call=name), line)
                )

    def _use(self, package: str, arguments: list[list[Token]], line: int) -> None:
        for argument in arguments:
            if package == "modules":
                value = self.value(argument)
                if isinstance(value, Place) and "/" in value.path or \
                        isinstance(value, Place) and value.path.lower().endswith(".r"):  # fmt: skip
                    self._add(value, line, say("sources"), "")
                continue
            path = _box_path(argument)
            if path is not None:
                self.code.files.append(Load(Place(path), line, say("imports"), kind="box"))

    def _apply(self, arguments: list[list[Token]], line: int) -> None:
        """`lapply(files, source)`: the function named as it is, not called."""
        _by_name, placed = _named(arguments)
        every = [*placed, *_by_name.values()]
        loaders = [arg for arg in every if len(arg) == 1 and arg[0][0] == "name"
                   and arg[0][1] in ("source", "sys.source", "source_python")]  # fmt: skip
        if not loaders:
            return
        rest = [arg for arg in every if arg is not loaders[0]]
        value = self.value(rest[0]) if rest else None
        self._add(value, line, say("sources"),
                  say("{call}() of files the code computes", call=loaders[0][0][1]))  # fmt: skip


def _box_path(argument: list[Token]) -> str | None:
    """The local module an argument of `box::use` names, `./m`, `../lib/m` or `lib/m`, with
    or without an alias before it and what it attaches after it; None for a package's name."""
    if len(argument) > 2 and argument[1][:2] == ("op", "="):
        argument = argument[2:]
    parts = []
    for kind, value, _at in argument:
        if (kind, value) == ("op", "["):
            break
        if kind not in ("name", "string") and (kind, value) != ("op", "/"):
            return None
        parts.append(value)
    path = "".join(parts)
    return path if "/" in path else None


def r_code(text: str) -> RCode:
    return _Reader(text).read()


__all__ = ["RCode", "r_code"]
